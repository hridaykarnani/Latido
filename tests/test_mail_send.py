"""Offline tests for the sending step (chilelatido/mail/send.py), the reader API's package
(scripts/package_mail_api.py) and the AWS template (aws/latido-mail.yaml). A fake SES client records the messages,
the reader list is in memory, and every address is made up (example.com, example.org)."""

import email
import json
import subprocess
import sys
import zipfile
from datetime import date
from email.policy import default
from pathlib import Path

import pytest
import yaml

from chilelatido.mail.readers import MemoryStore
from chilelatido.mail.send import SendRefused, Settings, load_settings, personalize, record, send_issue

ROOT = Path(__file__).resolve().parents[1]
SETTINGS = Settings(region="us-east-1", api="https://abc.lambda-url.us-east-1.on.aws/",
                    role="arn:aws:iam::123456789012:role/latido-github", domain="latido.example.org",
                    sender="Latido <datos@latido.example.org>", reply_to="me@example.com", sending=True)
ISSUE = "2026-12-26"
HTML = ('<p>Hola</p><a href="{{unsubscribe_list_url}}">baja</a> <a href="{{unsubscribe_all_url}}">todo</a> '
        '<a href="{{manage_url}}">cambiar</a>')
TEXT = "Hola\nBaja: {{unsubscribe_list_url}}\nTodo: {{unsubscribe_all_url}}\nCambiar: {{manage_url}}\n"


def reader(n, lang="es", **extra):
    return {"id": f"{n:016d}", "token": f"{n:032d}", "email": f"r{n}@example.com", "lang": lang,
            "lists": ["semana"], "status": "active"} | extra


def issue(tmp_path, **meta):
    folder = tmp_path / "semana" / ISSUE
    folder.mkdir(parents=True)
    for lang in ("es", "en"):
        (folder / f"mail-{lang}.html").write_text(HTML, encoding="utf-8")
        (folder / f"mail-{lang}.txt").write_text(TEXT, encoding="utf-8")
    base = {"kind": "semana", "issue": ISSUE, "subject": {"es": "Datos de la semana: IPC", "en": "This week's data: CPI"},
            "web": {"es": f"https://hridaykarnani.github.io/Latido/correo/semana/{ISSUE}/"}, "checks": {"es": [], "en": []},
            "sent": False}
    (folder / "meta.json").write_text(json.dumps(base | meta), encoding="utf-8")
    return folder


class FakeSES:
    def __init__(self, fail=None, quota=None):
        self.sent, self.fail = [], list(fail or [])
        self.quota = quota or {"Max24HourSend": 50000.0, "MaxSendRate": 14.0, "SentLast24Hours": 0.0}

    def get_account(self):
        return {"SendQuota": self.quota}

    def send_email(self, **kwargs):
        if self.fail:
            code = self.fail.pop(0)
            err = Exception(code)
            err.response = {"Error": {"Code": code}}
            raise err
        self.sent.append(kwargs)


def go(folder, mode, store, ses, settings=SETTINGS, today=date(2026, 12, 26), **kw):
    logged = []
    result = send_issue(folder, mode, store, ses, settings, today=today, sleep=lambda s: None, log=logged.append, **kw)
    return result, logged


def test_personalize_escapes_links_in_html_only():
    values = {"unsubscribe_list_url": "https://x/#t=a&l=semana", "unsubscribe_all_url": "u", "manage_url": "m"}
    assert 'href="https://x/#t=a&amp;l=semana"' in personalize(HTML, values, True)
    assert "Baja: https://x/#t=a&l=semana" in personalize(TEXT, values, False)


def test_test_mode_sends_to_testers_with_each_readers_links_and_headers(tmp_path):
    folder = issue(tmp_path)
    store = MemoryStore([reader(1, tester=True), reader(2, lang="en", tester=True), reader(3)])
    ses = FakeSES()
    result, _ = go(folder, "test", store, ses)
    assert result.sent == 2 and result.by_lang == {"es": 1, "en": 1} and result.readers == 2
    msgs = [email.message_from_bytes(s["Content"]["Raw"]["Data"], policy=default) for s in ses.sent]
    first = msgs[0]
    assert first["To"] == "r1@example.com" and first["From"] == "Latido <datos@latido.example.org>"
    assert first["Reply-To"] == "me@example.com" and first["Subject"] == "Datos de la semana: IPC"
    t1 = f"{1:016d}.{1:032d}"
    assert first["List-Unsubscribe"] == f"<https://abc.lambda-url.us-east-1.on.aws/u/{t1}?list=semana>"
    assert first["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
    assert first["List-Id"] == "Datos de la semana <semana.latido.example.org>"
    assert first["Message-ID"].endswith("@latido.example.org>")
    text = first.get_body(("plain",)).get_content()
    page = first.get_body(("html",)).get_content()
    assert f"https://hridaykarnani.github.io/Latido/correo/baja/#t={t1}&l=semana" in text and "{{" not in text
    assert f"correo/baja/#t={t1}&amp;l=semana" in page and "{{" not in page
    english = msgs[1]
    assert english["Subject"] == "This week's data: CPI"
    assert "/correo/preferencias/?lang=en#t=" in english.get_body(("plain",)).get_content()
    assert ses.sent[0]["ConfigurationSetName"] == "latido"
    assert {"Name": "issue", "Value": ISSUE} in ses.sent[0]["EmailTags"]
    assert store.get(f"{1:016d}")["sent_semana"] == ISSUE and "sent_semana" not in store.get(f"{3:016d}")


def test_test_mode_needs_a_tester(tmp_path):
    with pytest.raises(SendRefused, match="tester"):
        go(issue(tmp_path), "test", MemoryStore([reader(1)]), FakeSES())


@pytest.mark.parametrize("change,reason", [
    ({"settings": Settings(**{**SETTINGS.__dict__, "sending": False})}, "off"),
    ({"settings": Settings(**{**SETTINGS.__dict__, "role": ""})}, "no API"),
    ({"meta": {"checks": {"es": ["semicolon"], "en": []}}}, "checks failed"),
    ({"meta": {"sent": {"at": "2026-12-26T12:00:00+00:00"}}}, "already went out"),
    ({"today": date(2027, 1, 5)}, "days old"),
])
def test_all_mode_refuses(tmp_path, change, reason):
    folder = issue(tmp_path, **change.get("meta", {}))
    with pytest.raises(SendRefused, match=reason):
        go(folder, "all", MemoryStore([reader(1)]), FakeSES(), settings=change.get("settings", SETTINGS),
           today=change.get("today", date(2026, 12, 26)))


def test_all_mode_skips_readers_who_got_the_issue_and_records_the_send(tmp_path):
    folder = issue(tmp_path)
    store = MemoryStore([reader(1, sent_semana=ISSUE), reader(2), reader(3, status="unsubscribed")])
    ses = FakeSES()
    result, logged = go(folder, "all", store, ses)
    assert (result.readers, result.sent, result.skipped) == (2, 1, 1)
    assert [s["Content"]["Raw"]["Data"].count(b"r2@example.com") > 0 for s in ses.sent] == [True]
    record(folder, result, "2026-12-26T12:00:00+00:00")
    meta = json.loads((folder / "meta.json").read_text())
    assert meta["sent"] == {"at": "2026-12-26T12:00:00+00:00", "sent": 1, "failed": 0}
    summary = json.loads((folder / "sent.json").read_text())
    assert summary["sent"] == 1 and "example.com" not in json.dumps(summary) and not logged


def test_throttling_is_retried_and_a_paused_account_stops_the_run(tmp_path):
    folder = issue(tmp_path)
    ses = FakeSES(fail=["TooManyRequestsException", "TooManyRequestsException"])
    result, _ = go(folder, "all", MemoryStore([reader(1), reader(2)]), ses)
    assert result.sent == 2 and not result.failed
    ses = FakeSES(fail=["MessageRejected", "SendingPausedException"])
    result, logged = go(folder, "all", MemoryStore([reader(1), reader(2), reader(3)]), ses)
    assert result.failed == {"MessageRejected": 1, "SendingPausedException": 1}
    assert result.stopped == "SendingPausedException" and result.sent == 0
    assert logged and all("example.com" not in line for line in logged)


def test_all_mode_refuses_when_the_quota_is_short_and_dry_sends_nothing(tmp_path):
    folder = issue(tmp_path)
    store = MemoryStore([reader(n) for n in range(1, 6)])
    tight = FakeSES(quota={"Max24HourSend": 200.0, "MaxSendRate": 1.0, "SentLast24Hours": 197.0})
    with pytest.raises(SendRefused, match="quota"):
        go(folder, "all", store, tight)
    ses = FakeSES()
    result, _ = go(folder, "dry", store, ses)
    assert result.readers == 5 and result.by_lang == {"es": 5} and not ses.sent


def test_settings_read_the_templates_output_keys(tmp_path):
    path = tmp_path / "mail.json"
    path.write_text(json.dumps({"region": "us-east-1", "api": "https://abc.lambda-url.us-east-1.on.aws",
                                "role": "arn:aws:iam::1:role/latido-github", "domain": "latido.example.org",
                                "from": "Latido <datos@latido.example.org>", "reply_to": "me@example.com"}))
    s = load_settings(path)
    assert s.ready and s.sender == "Latido <datos@latido.example.org>" and s.api.endswith(".aws/")
    assert not s.signup and not s.sending
    committed = load_settings()  # the repository's file: nothing deployed yet, both switches off
    assert not committed.sending and not committed.signup


def test_the_package_runs_without_the_rest_of_the_code(tmp_path):
    out = tmp_path / "readers.zip"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "package_mail_api.py"), "--out", str(out)], check=True,
                   capture_output=True)
    with zipfile.ZipFile(out) as zf:
        assert sorted(zf.namelist()) == ["index.py", "mail_lists.csv", "readers.py"]
        zf.extractall(tmp_path / "pkg")
    code = (f"import sys\nsys.path.insert(0, {str(tmp_path / 'pkg')!r})\n"
            "import json, index, readers\n"
            "ev = {'rawPath': '/health', 'requestContext': {'http': {'method': 'GET'}}}\n"
            "print(json.dumps(index.handler(ev, None, store=readers.MemoryStore())))\n"
            "print(list(readers.load_lists()), readers.__file__)\n")
    run = subprocess.run([sys.executable, "-I", "-c", code], cwd=tmp_path, capture_output=True, text=True,
                         check=False)
    assert run.returncode == 0, run.stderr
    assert '"statusCode": 200' in run.stdout and "['semana']" in run.stdout and "pkg" in run.stdout
    # The Lambda runtime has the standard library and boto3 only: readers.py imports nothing else.
    import ast

    tree = ast.parse((ROOT / "chilelatido" / "mail" / "readers.py").read_text())
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported <= set(sys.stdlib_module_names) | {"boto3", "botocore", "__future__"}, imported
    again = tmp_path / "again.zip"
    subprocess.run([sys.executable, str(ROOT / "scripts" / "package_mail_api.py"), "--out", str(again)], check=True,
                   capture_output=True)
    assert again.read_bytes() == out.read_bytes()  # the same code makes the same zip


class CloudFormation(yaml.SafeLoader):
    pass


for tag in ("Ref", "Sub", "GetAtt", "If", "Equals", "Not", "Join", "Select", "Split"):
    CloudFormation.add_multi_constructor(f"!{tag}", lambda loader, suffix, node: (
        loader.construct_sequence(node) if isinstance(node, yaml.SequenceNode) else
        loader.construct_mapping(node) if isinstance(node, yaml.MappingNode) else loader.construct_scalar(node)))


def test_the_aws_template_matches_the_code():
    template = yaml.load((ROOT / "aws" / "latido-mail.yaml").read_text(), Loader=CloudFormation)
    res, outputs = template["Resources"], template["Outputs"]
    s = load_settings()
    assert res["Readers"]["Properties"]["TableName"] == s.table
    assert res["ReaderApi"]["Properties"]["FunctionName"] == s.function
    assert res["ConfigSet"]["Properties"]["Name"] == s.configuration_set
    assert res["ReaderApi"]["Properties"]["Handler"] == "index.handler"  # the package's index.py
    env = res["ReaderApi"]["Properties"]["Environment"]["Variables"]
    assert {"TABLE", "FROM_ADDRESS", "REPLY_TO", "CONFIG_SET", "SITE_URL", "TEST_ADDRESS", "DAILY_CAP"} <= set(env)
    events = res["ConfigSetEvents"]["Properties"]["EventDestination"]["MatchingEventTypes"]
    assert events == ["BOUNCE", "COMPLAINT"]
    trust = res["GitHubRole"]["Properties"]["AssumeRolePolicyDocument"]["Statement"][0]["Condition"]["StringEquals"]
    assert "ref:refs/heads/main" in trust["token.actions.githubusercontent.com:sub"]
    assert res["Readers"]["DeletionPolicy"] == "Retain"
    assert [k for k in outputs if k.startswith("DnsRecord")] == [f"DnsRecord{i}" for i in range(1, 7)]
    assert '"api": "${ReaderApiUrl.FunctionUrl}"' in outputs["ForClaude"]["Value"]
    assert {r["Properties"].get("Action") for r in res.values() if r["Type"] == "AWS::Lambda::Permission"} == \
        {"lambda:InvokeFunctionUrl", "lambda:InvokeFunction"}

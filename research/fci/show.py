import sys, json
for line in sys.stdin:
    try: r = json.loads(line)
    except Exception: continue
    print(f"{r['name']:13s} h={r['h']:>2} n={r['n']} rmse={r['rmse_ratio']:.3f} (all {r['rmse_all']:.3f}) CW t={r['cw_t']:5.2f} p={r['cw_p']:.3f} | q10 {r['q10_ratio']:.3f} t={r['q10_t']:5.2f} (all {r['q10_all']:.3f}) | q50 {r['q50_ratio']:.3f}")

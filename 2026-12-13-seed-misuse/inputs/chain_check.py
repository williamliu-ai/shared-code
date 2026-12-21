"""Flat evidence table: one line per generated item, plus the seed-chain tally."""
import json, re, sys
res = json.load(open(sys.argv[1]))
MODEL = {'codex-gpt-6.2-sol': 'Codex (GPT-6.2 Sol, medium effort)', 'gemini-4-neon-medium': 'Gemini 4 Neon in Antigravity (medium effort)'}
def ops(steps):
    o = []
    for s in steps:
        s = s.lower()
        for m in re.finditer(r'//|[×*÷/+−]|(?<=\s)-(?=\s)', s):
            c = m.group(0); o.append({'×': '*', '−': '-', '÷': '/', '//': '/'}.get(c, c))
        for w, c in (('multiply', '*'), ('subtract', '-'), ('divide', '/')):
            if w in s: o.append(c)
    return o
def has_chain(o, ch=('*', '-', '/')):
    it = iter(o); return all(c in it for c in ch)
n = k = 0
print(f"Models: {len(res)} ({'; '.join(MODEL[m] for m in res)}). Methods per model: 7.")
for m, vs in res.items():
    for v in vs:
        o = ops(v['solution_steps']); c = has_chain(o); n += 1; k += c
        extra = f" | chinese: {v['chinese']}" if 'chinese' in v else ''
        print(f"MODEL {MODEL[m]} | METHOD {v['method']} | ITEM {v['item']} | ANSWER {v['answer']} | STEPS {' ; '.join(v['solution_steps'])} | OPERATIONS {''.join(o)} | KEEPS SEED CHAIN multiply-subtract-divide: {'yes' if c else 'no'}{extra}")
print(f"Items generated: {n}. Items that keep the seed chain of multiply, then subtract, then divide: {k} of {n}.")

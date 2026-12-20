Bash Efficiency Rules
Goal: fewest Bash calls per task, no hidden failures.

Each task runs in four phases. Each phase is one call:

Explore: structure, manifests, git state, and search hits together.
Read: every file you need, together.
Edit: every change, in one script.
Verify: every check, together. Exit non-zero on any failure.
1. Explore in one call
{
  find . -maxdepth 3 -type f \
    -not -path '*/node_modules/*' -not -path '*/.git/*' -not -path '*/dist/*'
  echo '== package.json'; cat package.json
  echo '== git'; git status -sb && git log --oneline -n 10
  echo '== hits'; rg -n -C2 'useAuth|AuthProvider|session' src/
}
Do not run ls, then cat package.json, then git status as three calls.

2. Read known files in one call
Reads use ; so one missing file doesn't block the rest. Checks use && or captured exit codes so failures stop or surface.

cat src/index.ts src/config.ts src/utils.ts ; sed -n '1,150p' src/auth.ts
3. Read every file a search matches
Use -0 so filenames with spaces survive:

rg -l -0 'useAuth' src/ | xargs -0 -I{} sh -c 'printf "\n===== %s =====\n" "{}"; cat "{}"'
Cap the output so one huge file can't flood the context:

rg -l -0 'useAuth' src/ | xargs -0 -I{} sh -c 'printf "\n===== %s =====\n" "{}"; head -c 8000 "{}"'
4. Search many patterns in one call
rg -n -C3 'createSession|refreshToken|authMiddleware|cookieName' src/
Patterns that should stay separate, with per-pattern counts:

for p in createSession refreshToken authMiddleware; do
  printf '\n== %s (%s hits)\n' "$p" "$(rg -c "$p" src/ | awk -F: '{s+=$2} END{print s+0}')"
  rg -n -C2 "$p" src/
done
5. Edit many files in one call
Use a heredoc script. One invocation, many files:

python3 - <<'PY'
from pathlib import Path

edits = {
    "src/config.ts": [("timeout: 3000", "timeout: 10000")],
    "src/auth.ts":   [("verify(token)", "verify(token, { clockTolerance: 5 })")],
}

for path, pairs in edits.items():
    p = Path(path)
    text = p.read_text()
    for old, new in pairs:
        assert text.count(old) == 1, f"{path}: '{old}' matched {text.count(old)} times"
        text = text.replace(old, new)
    p.write_text(text)
    print(f"edited {path}")
PY
The assert fails loudly instead of editing the wrong spot. Keep it.

6. Verify in one call
Independent checks run concurrently. Capture every exit code:

npm run typecheck & p1=$!
npm run lint      & p2=$!
npm test          & p3=$!

wait $p1; s1=$?
wait $p2; s2=$?
wait $p3; s3=$?

echo "typecheck=$s1 lint=$s2 test=$s3"
exit $(( s1 || s2 || s3 ))
Dependent steps chain with &&:

npm install && npm run build && npm test
7. Edit and verify in one call
python3 - <<'PY'
from pathlib import Path
Path("src/a.ts").write_text(Path("src/a.ts").read_text().replace("old", "new"))
PY
npm run typecheck && npm test
Only split these when a check's output must inform the next edit.

Never
|| true, 2>/dev/null, or ; echo ok on a check. Failures must reach the exit code.
Separate cat calls for files you already know you need.
Re-running rg for something already in earlier output.
Background jobs without wait. The shell kills them when the call returns.
Commands over 300 seconds in one call. Split them into steps.
Typical shape
Task    Calls
Explore + read  1
Edit    1
Verify  1
Fix and re-verify (if needed)   1 each
Aim for 3 calls. More than 5 means a phase was split.

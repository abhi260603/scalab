# Upgrading Java Libraries Safely (Plain-English Guide)

Imagine you are upgrading a library in a Java project—like moving a spreadsheet dependency from an older version to a newer one—and you want an automated assistant to do it safely without letting an AI guess.

## The Core Idea

Instead of asking an AI "Is this upgrade safe?", you run a few small scripts that check the facts first, then hand one final scorecard to the right next step.

## How the Pipeline Works

1. **Make a side copy of the repo:** Use a temporary Git worktree so your real folder stays untouched while builds and checks run.
2. **Take a before-and-after shopping list:** Record which libraries and sub-libraries Maven pulled before the upgrade, bump the version in the copy, compile the code, and record the list again.
3. **Spot what changed:** Compare the two lists to see which helper libraries were added, dropped, or shifted in version.
4. **Check for broken parts:** Run a compatibility tool (`japicmp`) to list classes, methods, or fields that disappeared or changed, then turn that bulky report into a clean list of names.
5. **Check if your code actually uses the broken parts:** Compare the broken list against your compiled modules. If a library removed something you never call, it is much less scary.
6. **Check the paperwork:** Make sure the report files are not corrupted and match the modules Maven actually built.
7. **Write one final scorecard (`run_manifest.json`) and route it:**
   - **PASS:** Looks safe -> open a pull request.
   - **WARN_REVIEW:** Something changed that you actually touch -> send to a fixer step to adjust versions, exclusions, or code.
   - **BLOCK:** Build failed or something critical is missing -> stop and ask a human.

## Why It Is Built This Way

- **Receipts over vibes:** Scripts prove what broke; the AI only decides what to do next.
- **No mess left behind:** Worktrees keep failed experiments out of your main branch.
- **Less false alarm:** A breaking change in code you never call should not stall every upgrade.

## The Hidden Middleman Problem (Shared Transitive Drift)

Sometimes upgrading **Library B** also forces a shared helper library (**Library T**) to jump from an older version to a newer one. Even if your own code compiles and **Library B** looks fine on paper, another untouched library (**Library A**) on the same classpath can still expect the old version of **Library T**.

### How the Chain Can Break

- **Your code -> Library B:** Looks fine, and the build passes.
- **Library B (new) -> Library T (new):** Works as expected.
- **Library A (untouched) -> Library T (new):** Breaks at runtime (for example, a missing method, changed signature, or different behavior) because **Library A** was never upgraded alongside **Library B**.

### Current MVP Coverage

Right now, the basic pipeline only flags that **Library T** changed versions—it does **not** automatically check whether **Library A**'s calls into **Library T** still survive. Until that extra check is added, treat any shifted shared dependency as a reason to review or run targeted runtime tests rather than auto-merging.
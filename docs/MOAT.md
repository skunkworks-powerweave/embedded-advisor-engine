# The moat: a coach that can't nag, by construction

## The problem

Showing an in-app tip is trivial. Operating a *coaching surface* — many tips,
many users, over a long relationship — is not, and the gap is where products
annoy people into turning the whole feature off:

- the same tip re-fires after a user has already dismissed it;
- a hint nags someone who's clearly mastered the thing it's about;
- two tips fire seconds apart, then two more, until the panel is noise;
- a tip floods because a cooldown was a convention, not a guarantee;
- one badly-written tip throws and takes the whole guidance system down with it.

Each of these is usually patched per-tip, late, inconsistently — a `seen?` flag
on this one, a timestamp check on that one, a try/except someone forgot.

## The structural advantage

`embedded-advisor-engine` makes the *restraint* load-bearing structure. Every
hint, from every persona, passes through one ordered, first-match-wins gate
before it can be delivered:

```
permanent dismissal → mastery reached → frequency cooldown
   → (repeat_for_emphasis bypass) → lifetime show cap
   → per-persona session cap → global session cap
```

Because the gate **is** the dispatch, a coach physically cannot:

- re-show a permanently-dismissed hint (Layer 1 short-circuits first);
- nag past a mastery threshold (Layer 2);
- exceed its cooldown (Layer 3 — and the one deliberate-repetition escape hatch
  *still* respects cooldown);
- exceed its lifetime or per-session show budget (Layers 4–6).

Two more properties make it safe to put on a hot request path: **per-persona
isolation** (the engine wraps each `evaluate()` in a guard, so a broken persona
is skipped, never fatal) and **fail-closed suppression** (if the suppression
check itself errors, the hint is *withheld* — the failure mode is silence, never
spam).

## Why it is hard to replicate

The individual checks aren't exotic; the **assembled discipline** is. Reproducing
it means getting the layer *order* right (dismissal must beat cooldown; the
repeat bypass must apply to exactly one layer), threading session-scoped vs
lifetime counters correctly through a repository, isolating persona failures,
deciding fail-closed at every catch site — and then proving each layer fires in
isolation with adversarial tests. That's the work most teams discover only after
the "too many popups" complaints arrive. Forking inherits it done.

## Where it pays off most

Any product with a long-lived in-app assistant, onboarding coach, or
"next best action" surface — where the difference between *helpful* and
*uninstalled* is whether the system knows when to stay quiet. The mastery and
dismissal layers turn "the assistant won't stop talking" into "the assistant
faded out exactly as I learned the product." And because events, personas, and
axes are all caller-supplied, the same governed engine drops into any domain
without carrying someone else's vocabulary.

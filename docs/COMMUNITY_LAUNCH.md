# Community launch plan — ContinuityLab alpha

Practical outreach plan for the public alpha. **Every external post requires
explicit owner approval before it is published** (AGENTS.md §9 and the owner's
standing instruction). This document is a plan, not a record of posted activity.

## Ground rules (non-negotiable)

- No purchased stars, upvotes, followers or engagement.
- No fake accounts, sockpuppets or astroturfing; disclose affiliation
  (owner/maintainer) in every post and comment.
- No spamming communities; respect each community's self-promotion rules and
  posting frequency limits.
- No automated engagement (bots posting, auto-replies, vote scripts).
- No promotional posts on external platforms without prior owner approval.
- All claims stay accurate: this is an **alpha**; say so in every post.

## Key product information (copy-paste block)

- **One-liner:** ContinuityLab detects *behavioural* save-game regressions across
  game versions — not just "does the save load".
- **Elevator pitch:** Game updates break player saves in ways load-tests never
  show: quest chains stall, abilities vanish, regions lock, inventories corrupt.
  ContinuityLab loads historical saves into a baseline and a candidate build,
  executes equivalent semantic gameplay actions, compares observations against
  declarative behavioural contracts, and reports the first meaningful divergence
  with a minimised, reproducible reproducer. A release gate fails CI when
  contracts are violated.
- **Install (released wheel, no build needed):**
  `pip install https://github.com/kaykriz/continuitylab/releases/download/v0.2.0-alpha/continuitylab-0.2.0-py3-none-any.whl`
  then `continuitylab demo` (self-contained regression demo, no Godot needed).
- **Repository:** https://github.com/kaykriz/continuitylab (MIT, public issues)
- **Release:** https://github.com/kaykriz/continuitylab/releases/tag/v0.2.0-alpha
- **Docs:** README.md, docs/ADAPTER_PROTOCOL.md, docs/BEHAVIOUR_CONTRACTS.md,
  docs/TESTING.md, docs/PRIOR_ART.md, ARCHITECTURE.md
- **Honest limitations (always state):** alpha software; exploration is bounded
  and reports completeness honestly; minimised reproducers are labelled
  "locally minimised (ddmin); not proven globally shortest"; demonstration game
  is a synthetic integration target, not a shipped commercial game.
- **Disclosure line (use verbatim):** "This project was developed with the
  assistance of local AI agents under the owner's direction and verification.
  It runs entirely locally: no telemetry, no accounts, no mandatory AI or paid
  services."
- **Visual assets for posts:** `media/demo.gif`, `media/screenshots/*.png`,
  `media/social-preview.png` (all captured from the real alpha build).

## Target communities (check current rules before posting)

| Community | Fit | Notes |
|---|---|---|
| Hacker News (Show HN) | High | Technical audience; post the "why behavioural regression detection" angle; expect scrutiny of claims — keep the alpha disclaimer and limitations visible. |
| Reddit r/godot | High | Godot community; the reference adapter and demo game are directly relevant; check current self-promotion rules and flair requirements. |
| Reddit r/Python | Medium | FastAPI/CLI project; focus on the engineering (contracts, adapters, release gate). |
| Reddit r/opensource | Medium | Launch announcement; be transparent about AI-assisted development. |
| Reddit r/gamedev | Medium | Use the weekly Show Off / self-promotion threads rather than standalone posts where required. |
| Godot forums + Discord | High | Adapter protocol and demo game; participate genuinely before posting; no cross-post bursts. |
| dev.to / Hashnode | High | Long-form article: "Why 'the save loads' is not compatibility testing"; embed demo.gif; cross-link repo. |
| Lobsters | Medium | Show HN-style; technical tone only. |
| awesome-godot / awesome-python lists | Low-Medium | Submit PRs adding the repo only if the list's criteria are met; one PR per list. |
| Mastodon / X (#gamedev, #godot) | Low | Only with owner approval; follow platform norms for tool announcements; no engagement pods. |

## Posting guidelines

1. **One post per community**, spaced at least a week apart; never blast the
   same link across communities in one day.
2. **Lead with the problem**, not the product: save-compatibility testing gap,
   then what ContinuityLab does, then the demo.
3. **Disclose** in every post: alpha status, owner/maintainer affiliation, and
   the AI-assisted-development line above.
4. **Include reproducible proof**: the `continuitylab demo` command and its
   exit code, plus one screenshot or the GIF. Never claim results that were not
   run.
5. **Engage honestly for 48–72 hours** after posting: answer questions, accept
   criticism, file issues for real defects reported; no defensive or
   promotional replies to off-topic criticism.
6. **Timing:** Hacker News Tue–Thu ~14:00–16:00 UTC; Reddit weekday mornings in
   the community's dominant timezone; avoid holiday weeks and major game-launch
   news cycles.
7. **Update, don't delete:** if a post ages out, leave it; accuracy over optics.

## Suggested sequence (owner-approved posts only)

- **Week 1:** dev.to/Hashnode article + Hacker News Show HN (article first by
  ~24 h so HN links to existing write-up).
- **Week 2:** Reddit r/godot and r/Python (separate days), Godot forum thread.
- **Week 3:** r/opensource launch post; awesome-list PRs where criteria met.
- **Ongoing:** issue-tracker responsiveness; release notes for each release; no
  star-chasing campaigns.

## Metrics (honest, no vanity targets)

- Unique visitors and referrers from GitHub Insights (public repo).
- Clone/fork counts as a rough reach signal only.
- Issue/PR quality and response time; discussion substance in posts.
- Demo command success reports from strangers (the real adoption signal).
- Explicitly **not** tracked as goals: star count, upvote counts, follower counts.

## Approval gate

Before any post: prepare draft text + assets, present to the owner, publish
only after explicit approval. Record the approved post URL, date and community
in this file's changelog section below once published.

## Changelog of published outreach

_(empty — nothing has been posted externally as of 2026-12-10)_

## Social preview image

GitHub has no public REST endpoint for repository social preview images, so
`media/social-preview.png` (1280×640) ships in the repository and must be
uploaded once by the owner: **Settings → General → Social preview → Upload**
on https://github.com/kaykriz/continuitylab/settings.
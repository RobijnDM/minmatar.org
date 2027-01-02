# Toasts in the top right: what changes, and what it builds on

Status: approved ([#4306](https://github.com/minmatarfleet/minmatar.org/issues/4306)), not built. It changes where the shared toast stands and how it looks. When to use one, and what stays in the page,
is still in [the first standard](../toasts/README.md). The screens are the images in this folder: the site's own code with test data.

A pilot who has just approved something can press the next button straight away, and can tell at a glance whether it worked.

## What is wrong today

- The toast stands at the bottom centre, where forms end. On the doctrine review page it covers Approve and Reject, so approving a list of
  changes means closing a toast each time.
- It is as wide and tall as its words, so two together have different sizes.
- A tick and an error look alike but for the red box, and "it worked, but" is shown as a failure.

## What was measured

90 pages, signed in as an admin, test data, January 2, 2027. Pages where a toast covers a button, field or switch on desktop (1440 x 900):

| Place | Page just opened | Scrolled to the end |
| --- | --- | --- |
| Bottom centre (today) | 13 | 9 |
| Bottom right | 7 | 7 |
| Top right | 0 | 21 |

Once scrolled, top right mostly covers Admin's "Find a setting" search, and a button on a few pages (Add timer, Accept). That was accepted:
it moves away by itself, and it is never where a form ends. On phones the toast covers Menu and the path at the top, also accepted, because
the action buttons are at the bottom.

## The rules

| Kind | Mark | Leaves |
| --- | --- | --- |
| It worked | Green circle, tick | After 5 seconds. Shows the seconds left and a bar that runs down |
| It worked, with a catch | Amber triangle, "!" | When it is closed. No seconds, no bar |
| It failed | Red octagon, cross | When it is closed. No seconds, no bar |

- **Two lines, one each.** The result in bold ("Change approved"), then the name or the reason in grey ("[FL33T] 10mn Exequror"). The name is
  cut with "…"; the result never is.
- **Pointed at, focused or tapped:** a cut line opens in full, and the seconds and the bar stop.
- **One next step:** Undo, Try again or a link, as today.
- **Two at once:** the newest in front, and the edge of the other 10px under it. When the front one leaves, the other is there.
- The marks differ in shape as well as color. The box is the same for all three.

## Sizes

| Rule | Desktop | Phone |
| --- | --- | --- |
| Place | 16px from the top, 24px from the right of the window | 4px from the top, 8px from both sides, over the top bar |
| Size | 400 x 64px | Full width x 52px |
| Mark | 28px | 24px |
| Text | 16px semibold, then 14px | The same |
| Bar | 3px, on the bottom edge, full width at 5 seconds | The same |
| Seconds | 14px grey, left of the close button | The same |
| Close, and the action | 44px | The same |

## What the build needs

- `Toast.astro` and `helpers/toast.ts`: split `text` into the result and an optional second line, add `tone: 'warning'`, the seconds, the bar
  and the pile. `leaves_at` already holds the time, and pointing already stops it.
- **Every message:** about 220 put the name in the sentence ("Change to {name} approved"). Each becomes a result and a name.
- **The limit is enforced, not advised.** A test reads every result in every language and fails when one is longer than fits beside an action on
  a 390px phone. The reason a backend gives when it refuses goes on the second line.
- Messages that say "but" become warnings: "Timer added, but not verified", "Claim approved, but … wasn't told".
- `toast_place` no longer needs its lift over a phone drawer's buttons. It still has to put the toast inside an open native dialog.
- Deployment Update stands at the bottom, so it no longer has to wait for toasts.
- With reduced motion the bar moves once a second. Screen readers hear the message once, and not the seconds.
- Update "Toasts" in `docs/frontend-design.md`, the toast's stories and its row in the Rust catalog.

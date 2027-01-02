# Quarterly survey: what changes, and what it builds on

Status: approved, not built yet ([#4298](https://github.com/minmatarfleet/minmatar.org/issues/4298)). It ships with the next survey, not while
one is open. The screens are the images in this folder: the site's own code with made-up pilots and figures, so don't use them to check a build.

A pilot tells leadership how the quarter went, in a few minutes, most likely with one thumb.

## The rules

- **Questions, keys and stored answers don't change.** Results are compared from quarter to quarter.
- **Six steps:** How it's going, Content, Your corporation, Tribes, A few extra questions, Open floor. Trial pilots get Onboarding second.
  "About you" goes, because nothing on it can be answered.
- **One five-part scale everywhere,** grey until picked. Quantity is in words (Too little, A bit little, About right, A bit much, Too much),
  stored as 1 to 5, because its best answer is the middle one.
- **No Optional or Required badges.** "Skip any question from here on." stands once, on the second step. Next always works: a missing
  answer gets an outline and "Pick one to go on."
- **Content brings back the quarter:** the four most flown doctrines of the last 90 days, the FCs, and the fleet role guides under Training.
- **Tribes have no N/A button.** "Skip any you don't know." One left empty is stored as N/A.
- **Say who reads it.** Survey managers see names with written answers. Ratings are shown as averages.
- **After Submit:** the pilot's fleets beside a typical pilot's, See upcoming fleets, and a quiet Change my answers.

## On a phone

- The first answer to a question brings the next one into view. Changing an answer doesn't move the page, and a step never
  advances by itself. With reduced motion the page jumps instead of sliding.
- Back and Next stay at the bottom. Scale buttons are 56px high, choices wrap as chips, text boxes start at one line and grow.
- Answers are kept on the device until they are sent, then cleared. Coming back opens the same step.
- The pop-up about going too fast stays. It matters more when answering is quicker.

## Voice

- A microphone in every text box, on the browser's own speech recognition (`SpeechRecognition`, `webkitSpeechRecognition` in Safari).
  Nothing is recorded or stored by us. Where the browser has none, such as Firefox, the button isn't shown.
- Listening shows the words as they come, with Done. Then the pilot checks the text. A refused microphone leaves the box as it was.
- Recording audio ourselves was turned down: in published studies far more pilots skip a question they have to record.
- To test on real phones, including links opened inside Discord. Some browsers send the audio to Apple or Google, so say that too.

## Background and sizes

| Part | Value |
| --- | --- |
| Layout | The form layout (`docs/design/page-layouts/README.md`): 800px column, the list of steps in the side column, no motion |
| Background | `PageCover`, one per step: `alliance-cover`, `fleets-cover`, `warzone-cover`, `capitals-tribe-cover`, `guides-cover`, `home-auga-cover` |
| Text | 48px title, 28px step, 22px section, 16px reading, 14px grey. Phones 24px and 20px for step and section |
| Panels | 24px inside, 32px between questions. Phones 16px and 28px, full width |

## What it builds on

- `frontend/app/src/pages/surveys/[id]/fill.astro`, `components/blocks/survey/`, `backend/surveys/`.
- `content_bracket_context()` returns the five newest fleets. It needs counts by doctrine.
- `/surveys/{id}/giveback` already has figures for the page after Submit, and no page uses it.
- Nothing stores whether a response came from a phone. Recording it needs a field.
- Not redrawn: the pop-ups, the closed, on leave and error pages, the list of surveys, results and the editor.

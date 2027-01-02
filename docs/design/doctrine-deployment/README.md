# The deployment's tab on Doctrines: what changes, and what it builds on

Status: approved, not built yet ([#4309](https://github.com/minmatarfleet/minmatar.org/issues/4309)). The screens are the images in this
folder: the site's own code, with real doctrines and made-up Ready marks. "Forward base" stands in for the deployment's name. A still
stands in for the background's loop.

Doctrines has a tab for the deployment and one for the home staging ([doctrine-tabs](../doctrine-tabs/README.md)). This marks which is
which, and gives the deployment's tab its campaign's look and trailer. The list's other rules stay as they are there.

![The deployment's tab and the Amamake tab on desktop](desktop.webp)

![Both tabs and the open trailer on a phone](phones.webp)

![The trailer open on desktop](trailer.webp)

![The deployment's tab with six doctrines, and signed out](more.webp)

## What changed while designing it

| First boards | Approved | Why |
| --- | --- | --- |
| "Deployment" and "Home" on the tabs | "Deployment" only | Once one of two is named, the other needs no word |
| The word as plain text, with a red badge drawn beside it when asked about | Plain text | A badge pulls the eye to the deployment while Amamake is open, and competes with the red line under the open tab |
| The trailer as a card in the last row's empty place, and across the page only when the rows were full | Always across the page | The full-width one was liked most. It doesn't read as one more doctrine |
| A "Watch the trailer" button beside the title, as the other way | Dropped | The strip was chosen |

## The rules

- The deployment's tab is the place's name, then "Deployment". A viewer who may not know where it is sees only "Deployment" (today's
  "Deployed"), and still gets the trailer: it is public.
- The deployment's tab has the campaign's background, and the home staging keeps its own. Today both show Amamake.
- The background is a short silent loop from the trailer. Phones and reduced motion get a still.
- The trailer is last, with a play button and the campaign's name. It loads and plays only when pressed, in the site's video window.
- The Deployment Update card stays off the deployment's tab while that is a small job.
- A deployment with no campaign keeps the word and gets nothing else. A campaign with no trailer gives its picture as the background,
  with no strip. Neither was drawn.

## Structure

| Part | Desktop | Phone |
| --- | --- | --- |
| Cards in a full row | 377 by 252, three in a row | 174 by 131, two in a row |
| Cards in a last row that isn't full | Two in a row, 571 by 252 | One, 358 by 179 |
| Trailer | 1152 by 252 | 358 by 179 |
| Play button | 64 | 44 |
| The word on the tab | `--step--2`, 600, in the tab's own colour | The same |

Sizes are in pixels: use the nearest token. Everything is 10 apart. On desktop, a row never holds one card: four doctrines are two and two,
five are three and two, seven are three, two and two. That is only for a tab with the trailer. Amamake keeps three equal cards in a row.

## What it builds on, and what it lacks

- **The word:** `SectionTabs` has `meta`, small text after a label. It is drawn at full opacity: fainter, the grey of a closed tab
  fell under 4.5:1. `doctrines_tabs` in `helpers/page_tabs.ts` sets it.
- **The cards:** six columns in `DoctrinesList` while there is a trailer, each card two or three wide.
- **The background:** `PageCover` takes `video` and `video_thumb`, and already leaves the video out on phones and with reduced motion.
  `pages/ships/doctrines.astro` names Amamake's cover for every tab.
- **The window:** `ContentViewer` plays YouTube videos, as a drawer on a phone.
- **Which campaign:** `/locations/stagings` ties a deployment to its campaign for members. Everyone else gets the campaign without its
  places, so a signed-out page has to work with the campaign alone. Send no place with it.
- **The pop-in card:** `Viewport` takes `deployment_update={false}`. The card is kept between pages, so check that one already showing
  leaves when a pilot opens this tab.
- **Missing:** a trailer link on a campaign, and a place to add it. `cover_image_url` is the nearest thing there is.
- **Missing:** the loop, cut from the trailer's original file. The others are in `public/videos/`, at about 1 MB each.

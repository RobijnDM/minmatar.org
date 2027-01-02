# Fleet pilots: what changes, and what it builds on

Status: approved, not built yet ([#4311](https://github.com/minmatarfleet/minmatar.org/issues/4311)). The screens are the images in this folder.
The fleet, pilots, places and all figures are made up, so don't use them to check a build.

An FC opens a fleet's Pilots tab to see who is coming, fix who shouldn't be, and fill what is missing. It replaces Participants and
Invites. The ship cards, picks and chance of coming stay as in [fleet-seats](../fleet-seats/README.md), except where this page differs.

## Where everything went

| Today | New place |
| --- | --- |
| Participants: Coming | Current, which everyone who sees the fleet gets |
| Participants: Roles, In fleet | Roles, last. In fleet returns once the fleet starts |
| Invites: To invite | Recommended |
| Invites: Invited | Current for those who said in, Pending for those who haven't answered |
| Sitting out | Under Current, dimmed, after Show all |
| Answer and time columns | Gone. The times are in the opened row |
| Invited as | The opened row, and under the name only when they bring something else |
| "6 waiting" on a card | "+3 likely", and a striped part of the bar |
| Also signed up | Other ships: the same line, which now filters the list |
| Invite others, beside the lists | Invite pilots, the red button in the bottom bar |
| Re-ping | The bottom bar under Pending, for everyone or for those picked |
| "8 in 10" | High, Medium or Low beside the bar |

## Lists and rows

- Current, Pending, Recommended, Roles. A pilot who doesn't manage the fleet gets the cards, Current and Roles.
- Columns under Current: pilot, characters, ships. Under Pending: pilot, asked for. Ships are icons, with a gold outline on one that fits
  no card.
- A row says something in words only when it is unusual: asked for another ship, might be late, might not make it, not delivered.
- An open row empties its characters and ships, because the lines under it list each ship with its character.
- Out, removed and expired pilots have no tick box, are dimmed, and come after "11 sitting out. Show all".

## Remove and expire

| | Ask for another ship | Remove from the fleet | Expire |
| --- | --- | --- | --- |
| Who | One ship, or pilots picked | Pilots picked | Pilots picked, or everyone pending |
| Their ships | Cleared | Cleared | They had none |
| The invite | Stays | Ends | Ends |
| Can they come back? | Yes | No: can't join or be invited to that fleet | Only by asking the FC |
| Weekly cap and metrics | Counts | Counts | Doesn't count |
| Asks first | Pop-up, with a note | Pop-up, with a note | No, a toast with Undo |
| Discord | "Bring another ship" | "Not this time", with the time to look out for a ping for other ships | The invite changes in place |

- Nothing expires by itself.
- The pop-up opens on "Ask for another ship", the milder one. Its button says what it does and to how many: "Ask 3 pilots".

## Likely

- High is 7 in 10 or better (green), Medium 4 to 6 (gold), Low under 4 (red). Bar and word share the color. Phones show only the word.
- For a pilot who hasn't answered, the card adds their own chance, lowered by the hours since the invite.
- The count on a card leaves out pilots who might not make it, as Invites does today. Participants counts them.

## Sizes

| Element | Desktop | Phone |
| --- | --- | --- |
| Row | Face 40, icons 40 | Face 40, small faces and icons 24 under the name |
| Small faces on a phone | | Only with more than one character |
| Quick picks in the bar | 10, 20 and the number that fills it | Only the number that fills it: three don't fit |
| Ship and place under a name | | Wraps: a long ship name doesn't fit on one line |
| Remove, Invite pilots | Small pop-up | Drawer from the bottom |

## Still open

- Re-ping on standard fleets too. It is drawn that way, and is private fleets only today.
- A finished fleet's tab as Pilots, showing who came. Not drawn.

## What it builds on

- `FleetInvites`, `FleetInvitedPilots`, `FleetSeatPilots`, `FleetSeatBar` and `FleetInviteDialog` in `frontend/app/src/components/blocks/`.
- `volunteer_hulls` in `backend/fleets/helpers/private_fleets.py`, and `WEEKLY_INVITE_CAP`.
- The toast, in its new place in [toasts-top-right](../toasts-top-right/README.md). The screens show the old place.

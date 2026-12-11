# Our own test visits

There is no real data to test on, so every visit here is one we built ourselves and for which we decided the right
answers first. A visit is a folder:

```
tests/visits/<name>/
  visit.json          what goes in: photos, transcript, voice notes, messages, which checklist
  expected.json       what must come out: answers per field, where each photo belongs, flags, what must stay empty
  transcript.txt      the conversation as we wrote it (→ transcript.json, Reonic's format)
  image_prompts.md    one prompt per photo, for an image model
  photos/             the generated photos: 01.png, 02.jpg, …
```

Score them with `python scripts/evaluate.py` (all) or `python scripts/evaluate.py aydin` (one). The app shows the
scores under "How we know it works", misses included. A visit whose photos are not there yet is skipped.

| Visit | Input | What it is hard at |
|---|---|---|
| becker, hoffmann, garage, conflict, followup, wallbox | the organisers' photos and transcripts, plus notes and emails we wrote | see each `visit.json` |
| aydin | conversation + 10 photos | photos contradict the homeowner (tiles, solar collectors, meter cabinet); asbestos carport; not the owner; timing changes at the end |
| petersen | conversation + 11 photos | existing PV and two meters; a radio advert and a phone call about another flat; a couple who disagree; a guess corrected by a measurement |
| novak | 5 voice notes + an email + 8 photos | no conversation at all; self-corrections; flat roof; owner lives elsewhere; a useless photo |
| schmitz | conversation + 8 photos | misheard questions; dark and unreadable photos; half a meter number; much must stay open |

## Making the photos

Use the **Gemini app** (gemini.google.com, "Create image"). The organisers' own 48 example photos were made with
it (their file names start with `Gemini_Generated_Image`), so ours will look like theirs.

1. Open `tests/visits/<name>/image_prompts.md`.
2. Start a **new chat** for that visit and paste the block under "Paste this first". It fixes the style and
   describes the house, so all photos of one visit show the same place.
3. Paste the prompts one at a time. Download each image at full size.
4. Save it into `tests/visits/<name>/photos/` under the number given: `01.png`, `02.png`, … The file type does
   not matter, only that the name starts with the number.
5. Look at each image once. If it does not show what the prompt asks for (the tank is missing, the tiles are
   the wrong shape), regenerate it. Wrong or garbled text on a meter or nameplate is fine:
   the expected answer is then set to what the picture really shows.
6. When a folder is complete, run `python scripts/evaluate.py <name>`.

Keep the planted flaws: the dark, blurred and accidental photos are part of the test.

## Writing a new visit

1. **Decide the answers first.** Pick 6 to 10 things that make it hard: a statement that changes later, a guess
   corrected by a measurement, a photo that contradicts the homeowner, a question nobody answers, something said
   about another house, a photo that is useless, an answer that fits no option.
2. **Write the conversation** as `transcript.txt`: one line per thing said, `1:` for the consultant, `2:` for the
   homeowner, `+20` for a pause while walking. Put the traps in, and small talk around them. Then
   `python scripts/make_transcript.py tests/visits/<name>/transcript.txt`.
3. **Write the photo prompts** as `image_prompts.md`: a block that describes the house, then one prompt per photo
   that names what must be visible. Leave out one or two photos the checklist requires, so that "missing" is tested.
4. **Write `visit.json`** (`name`, `about`, `transcript`, `photos`, optional `notes`, `messages`, `checklist`) and
   **`expected.json`**. Field keys are the `F..` numbers of the checklist, photo slots the `S..` numbers; both are
   printed by `python scripts/evaluate.py --fields`.

What `expected.json` understands:

| Entry | Meaning |
|---|---|
| `"F13": "Flat tile"` | exactly this option or text |
| `"F18": ["Hot water storage tank"]` | exactly these options |
| `"F17": null` | must stay empty (or be handed to a person) |
| `{"contains": ["68", "194"], "not": ["45"]}` | text must contain these and none of those |
| `{"status": "conflict"}` | the field must end in this state: `filled`, `missing`, `conflict`, `needs_human` |
| `{"any_of": ["No", null]}` | either is right |
| `{"is": "No", "from": "message"}` | right answer, and its evidence comes from that kind of source |
| `"photos": {"03": ["S06", "-"]}` | where the photo may be placed; `-` means not placing it is right |
| `"photo_issues": {"10": ["dark\|blur"]}` | the bad photo must be noticed as such |
| `"flags": [["asbestos"]]`, `"no_flags": [["asbestos"]]` | a flag that must, or must not, be raised |
| `"nowhere": ["Kiel"]` | a word that must not reach the checklist at all |

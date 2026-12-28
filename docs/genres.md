# docs/genres.md

# Genre conventions

What the `Genre` tag holds in this discography, and why. `tags genre` enforces none of it — it writes what it is given, verbatim. These are conventions for a person; `list genres` is what catches them slipping.

---

## 🗂️ Two layers

An audio file sits in exactly one folder. The tree is the **physical layer** — `DISCOGRAPHY/<shelf>/<region>/<artist>/<container>/<album>/` — and membership in it is exclusive: filing an artist under one shelf is a decision that picks a winner and loses every alternative. Duplicating the files to be in two places is not a solution, it is two copies to keep in step.

Genre is the **second layer**, and it is many-to-many. A file carries as many genres as it needs, separated by `;`, so the same records regroup along axes the tree cannot express — and nothing is copied, nothing moves, nothing has to be kept in step. The shelf says where an artist lives; the tag says what you would want to browse them beside.

Which is why **a genre that restates the shelf buys nothing.** Tagging every Traditional Sounds artist `Traditional` would be the path spelled a second way. The tag earns its place by saying what the path cannot:

- David Hudson is one folder and two groups: `Indigenous;(AUS) Didgeridoo` puts him under both, which no filesystem can do.
- Rodrigo Rodriguez sits under Japan for the instrument he plays, and one of his albums reads `(JPN) Shakuhachi;Classical` — Bach and Albinoni on shakuhachi, which belongs beside both and can be filed beside only one.

The physical layer is documented per shelf below, as each is settled.

---

## 📐 The rules

**The separator is `;`.** A compound genre is one string with punctuation in it, not several values: `(JPN) Shakuhachi;Classical`. Formats do support real multi-value fields, but a single string survives the FLAC → Opus conversion unexamined, where multi-value depends on every tool in the chain preserving it. Tell the player that `;` separates genres and it groups on the parts. `list genres` splits when counting; writing never splits.

**Countries use ISO 3166-1 alpha-3.** `(JPN)`, `(CHN)`, `(AUS)`, `(GIN)`. Alpha-2 was tried and abandoned: too many codes are English words or audio jargon — `(CD)` is DR Congo, `(ML)` is Mali, `(IN)` is India. These are read by a person at a glance, which is what scoreboards use three letters for.

**Where ISO has no answer, write the place's name.** `(Tibet)`, `(Sapmi)`, `(Kurdistan)`. The rule is "name the origin"; ISO is the shorthand where one exists. Mixed widths are the price of never being stuck. ISO 3166-3 codes for former countries are not used — nobody reads `SUHH` and thinks USSR.

**Genre values are plain ASCII.** `Mande`, not `Mandé`. `(Sapmi)`, not `(Sápmi)`. A tag has to survive the FLAC → Opus conversion and whatever encoding the phone assumes, and accented letters sort unpredictably — some collations file `é` after `z`, which would strand a genre at the bottom of the list away from its family. Prose about the music can spell things properly; the tag cannot afford to.

**General before specific.** Where one genre contains another, the broader leads: `Mande;(GIN) Djembe`, `Indigenous;(AUS) Didgeridoo`. The umbrella gathers everything of its kind in one place, and the country-plus-instrument sits inside it rather than scattering the family down the alphabet. The umbrella is named once and not repeated — `Mande;(MLI) Kora`, never `(Mande) Kora;(MLI) Kora`.

**Parentheses are for places, bare words for traditions.** `(MLI)`, `(JPN)`, `(Tibet)`, `(Sapmi)` say where something is from. `Mande`, `Indigenous`, `Throat-Singing`, `Classical` say what it is.

**Where neither contains the other, the browse bucket leads.** A crossover names two independent facts, not a general and a specific one — `(JPN) Shakuhachi;Classical` is Bach played on shakuhachi, and neither term is a subset of the other. First position then goes to the axis you would actually reach for it under, which for that record is the instrument: it sits with the other shakuhachi, and `Classical` records where the tunes came from.

Either way the list is flat and sorts alphabetically, so whatever leads is the only grouping there is. Decide once per tradition, not per record.

**Instrument over category.** `Djembe`, not `Drums`. `Didgeridoo`, not `Percussion`. Everything here is percussion or wind or voice, so those words do no work.

**`Indigenous` means indigenous** — minority or first peoples, not "folk" and not "traditional". Not the majority ethnic group of a country: Malinké are a plurality in Guinea, so Mamady Keita is a djembefola and not `Indigenous`. `Indigenous` rather than `Aboriginal` because only the first travels beyond Australia.

**`Classical` is Western art music** — Bach, Mozart, and the rest. Strictly the word means the 1750–1820 period, but every player and database uses it for the whole tradition, and consistency with them beats precision. Split it into `Classical;Baroque` and the like only if that ever becomes worth the trouble.

**Reuse a genre before inventing one.** The table below is the vocabulary. A new genre is worth adding when nothing there fits; a near-miss of something already listed is drift.

**A family either shares an umbrella or shares a prefix.** Both make a group findable on a phone, and they trade off differently:

- **Umbrella** — `Mande;(GIN) Djembe`. One entry gathers the whole family however its members are named. The cost is that the umbrella sorts wherever its own name falls, nowhere near its members.
- **Prefix** — e.g. `Soul - Southern`, `Soul - Psychedelic`. The family sorts adjacent and reads down as a block. The cost is no single entry holding all of it, and names nobody outside this library writes. Soul used it and dropped it.

Traditional Sounds uses umbrellas; Soul and Rap use neither, since their trees nest the family and the names stay as the world says them. Pick one per shelf and stay with it — mixing them inside a shelf is the drift `list genres` exists to catch.

---

## 📚 Shelves

### 🎤 Soul

American soul, roughly 1960 to the present. Organised by subgenre, then artist — `Soul/<X Soul>/<Artist>/`, e.g. `Soul/Southern Soul/Otis Redding/` — which is a different shape from Traditional Sounds and deliberately so: soul divides by sound rather than by place, so the sound is what the folders name.

The subgenre sits at artist level, not album level as on Jazz. A soul artist stays in one style for a whole career, where a jazz artist moves between several; the odd album that strays gets an album-level `.genre` instead of a folder.

The subgenre in the folder is the tag. One part per artist — no crossing terms so far, though the second layer is there if a record ever needs to sit beside another shelf.

Note that `Southern` and `Northern` are styles here, not places. Southern soul is the gospel-derived vocal over Memphis and Muscle Shoals horns; Northern soul is the uptempo 60s sound named after the English clubs that championed it. Both describe music, the way Delta blues or Chicago house do — a record made anywhere in that style still takes the name.

| Artist          | Genre                |
|-----------------|----------------------|
| Ann Peebles     | `Southern Soul`      |
| Baby Huey       | `Psychedelic Soul`   |
| Carol Woods     | `Uptown Soul`        |
| Curtis Mayfield | `Psychedelic Soul`   |
| Doris Duke      | `Southern Soul`      |
| Erykah Badu     | `Neo Soul`           |
| Gil Scott-Heron | `Progressive Soul`   |
| Laura Lee       | `Southern Soul`      |
| Lee Moses       | `Southern Soul`      |
| Little Ann      | `Northern Soul`      |
| Marvin Gaye     | `Progressive Soul`   |
| Otis Redding    | `Southern Soul`      |
| Wendy Rene      | `Southern Soul`      |

**On Carol Woods.** One album, *Out of the Woods* (1972), and the thinnest paper trail on the shelf — but the credits settle it. Cut at Bell Sound Studios in New York with Beau Ray Fleming producing, vocals and horns overdubbed in London by Ember's Mike Berry. A Queens singer, church-choir trained, covering Goffin and King and a Clarence Paul song first recorded by Marvin Gaye. Contemporary write-ups describe a full, rich voice and a post-Supremes feel. Arranged, pop-facing, and nowhere near the South: `Uptown Soul`.

**Deliberately not split: `Deep`.** Deep soul names the rawest, most gospel-drenched end, and Lee Moses and Doris Duke sit there. But the South is where the gospel is — that voice is not a separate category from Southern soul, it is what Southern soul means. Splitting them would carve one thing in two and leave every future artist to be assigned by feel.

### 🎙️ Rap

`Rap`, never `Hip-Hop`: hip-hop is the culture — DJing, MCing, graffiti, breaking — and this shelf holds the music.

Organised by region, then subgenre, then artist — `Rap/<region>/<Subgenre>/<Artist>/`. The region folder is named for its country — `Rap US`, `Rap UK` — and says which country the shelf half belongs to; the subgenre says what the music sounds like. Rap US is settled; Rap UK holds its one artist directly, with no subgenre folders yet.

The decision procedure and the log of rejected names live in [rap-subgenres.md](rap-subgenres.md); the roster is the tree itself, which a table here would only copy. What follows is what the shelf as a whole commits to.

**The subgenre names the feel.** Not the era, not the subject matter, not whether anyone raps on it. An artist scores on all of those at once, so a folder level that mixes them has no rule for picking a winner — it is not a hard call, it is an undecidable one, and it comes out differently every time it is redone. Three folders break this on purpose and are named below.

**Every genre here is a term someone outside this library uses, written the way they say it.** The concept has to exist and be documented, and the name is the term as people say it. `Rap` stays where it is part of the term — `Cloud Rap`, `Southern Rap`, `Jazz Rap` — because nobody says "Cloud" or "Southern" alone, and it is dropped where the term stands on its own — `Boom Bap`, `Drill`, `Trap`, `G-Funk`, `Horrorcore`, `Rage`. There is no `Rap - ` prefix: the shelf is already Rap, and the prefix said it again on every folder. A name invented here is a name only this shelf can read, and it makes every future filing a guess about what past-me meant. This rule has rejected more proposals than any other — `Rap - Soul`, `Rap - SoundCloud`, `Rap - Trap Florida`, `Rap - Trap Harlem` and `Rap - Boom Bap Detroit` (written as they were proposed) all described the music better than the real terms did, and all lost.

**Whole discography, not the best-known record.** An artist sits where their catalogue's centre of gravity sits. This is what kills otherwise-correct names: `Chipmunk Soul` describes early Kanye exactly, and describes three of his seventeen albums.

**The axis is per family, not per shelf.** Trap divides by scene because trap's scenes sound different; boom bap divides by generation because its generations do. Neither rule is the shelf's rule. The question each time is which axis the family actually splits along, and the answer is written down beside the family rather than assumed from the one next door.

**A scene earns a place in the name when the scene has a documented sound.** Atlanta trap and Brooklyn drill do. Florida does not — it holds Miami bass, Rick Ross and the SoundCloud wave, which are three different things. A folder named after a birthplace names nothing.

**One member is not a problem.** The shelf is a snapshot of a collection still being built, so a folder of one means the rest have not been ripped yet, not that the sound is imaginary. Open the folder when the term is real; the members follow.

**A family nests when two or more children share a documented parent genre.** `Trap/`, `Drill/` and `Boom Bap/` hold their children; everything else is flat. A child is named the way the world writes it — `Atlanta Trap`, `Chicago Drill`, `Rage` — so it is the nesting that groups the family, not a shared prefix. Drill is technically a trap derivative and is kept as its own family anyway; three levels buy nothing.

The parent folder holds no artists. A family member with no scene goes in a child named for the plain genre — `Generic Trap` — rather than loose in the parent.

#### The folders

```
Abstract Rap          Experimental Rap      Psychedelic Rap
Alternative Rap       G-Funk                Southern Rap
BASED                 Gangsta Rap           Trap/
Boom Bap/             Horrorcore              Atlanta Trap
  Modern Boom Bap     Jazz Rap                Generic Trap
  OG Boom Bap                                 Rage
Cloud Rap                                     Trap Metal
Conscious Rap
Drill/
  Chicago Drill
  New York Drill
```

**On `Trap` dividing by scene.** Atlanta is trap's origin and a named local scene distinguished from Memphis, New Orleans, Houston, Miami, Chicago and Detroit — 808s, fast hi-hats, sparse melodic hooks and heavy ad-libs. Rage and trap metal are documented trap derivatives rather than neighbours, which is why they nest here rather than sitting at root. `Rage` is the documented term (*rage*, also *rage rap*), and inside `Trap/` the short form says everything the long one would.

**On `Drill` dividing the same way, with the original going bare.** Drill originated in Chicago, so base drill is Chicago — which is why the documented derivatives are Brooklyn, Bronx, Atlanta, Detroit and Jacksonville, and Chicago is not among them. The shelf names it anyway for symmetry with its sibling. Brooklyn drill came back through UK drill six years later carrying a sliding 808 that is London's, not Chicago's; one folder for both would file two lineages under the older one's name.

**On `Boom Bap` dividing by generation instead.** Boom bap already means East Coast — it originated in the Northeastern US in the late 1980s and is the golden-age style, so `Boom Bap New York` would be the word said twice, and there is no Detroit boom bap. What does divide it is when an artist emerged, and the cut is clean: nothing in the collection debuts between 1995 and 2010. The rule is **debut before 2000 is OG, after is Modern** — a revivalist is modern by definition, which is why Joey Bada$$ sits beside Apollo Brown and not beside Wu-Tang.

This is the shelf's one era split and it is deliberate. The sources do not support it: Westside Gunn's *Flygod* (2016) is tagged boom bap, the same two words as KRS-One in 1993, and Griselda's in-house producer is tagged boom bap and East Coast hip hop. Everyone treats the modern lane as the same genre continued. The split is kept because the difference is audible and the cut is unambiguous, not because anyone else makes it.

**Three folders name something other than a sound, on purpose.** `Conscious Rap` names a stance, kept because conscious hip-hop is documented and the alternative for Kendrick is a `West Coast` folder that would be a location and nothing else; it means *the record is an argument and the writing carries it*, and an artist who merely writes well belongs under whatever they sound like. `Gangsta Rap` names subject matter, kept because Pusha's production changed completely mid-career and the lane is the only throughline; an artist goes there only when nothing sonic fits. `BASED` is the shelf's one invented name and holds the artists no term fits at all — not artists who are hard to place, artists for whom the vocabulary has nothing.

**Not yet needed: splitting `Psychedelic Rap` or `Conscious Rap`.** Both are the shelf's largest folders and both look like families waiting to happen. Psychedelic holds a Brooklyn scene — Beast Coast, Flatbush Zombies and its three solo members, The Underachievers, Powers Pleasant — but splitting on that would make it a crew folder rather than a sound one, and it would cut Beast Coast itself in half, since Pro Era's Joey Bada$$ and Capital Steez already sit in Modern Boom Bap. Conscious holds six artists who fit its typical jazz-leaning profile and two who sit there on writing alone; two exceptions is fuzz, not a pattern. Psychedelic splits the day *psychedelic trap* settles as a term for the Travis Scott and A$AP Rocky end, at which point it nests under `Trap/` by itself. Conscious splits the day a third artist lands there on writing rather than sound.

### 🪘 Traditional Sounds

Raw traditional and indigenous music: an artist playing a traditional instrument in a living tradition. Not "world music", which is a shipping category, and not any record that happens to be foreign. Organised by region, then artist.

The region folder says where the music comes from, not where the artist happens to live. Lyu Hong Jun has lived in Japan since 1980, but he is Chinese and 天平楽府 reconstructs Tang court repertoire — so he is filed under China and reads `(CHN) Classical`. Biography is not provenance.

| Artist            | Genre                         |
|-------------------|-------------------------------|
| Mamady Keita      | `Mande;(GIN) Djembe`          |
| Toumani Diabate   | `Mande;(MLI) Kora`            |
| David Hudson      | `Indigenous;(AUS) Didgeridoo` |
| Lyu Hong Jun      | `(CHN) Classical`             |
| Kohachiro Miyata  | `(JPN) Shakuhachi`            |
| Rodrigo Rodriguez | `(JPN) Shakuhachi`            |
| Koto Vortex       | `(JPN) Koto`                  |
| Huun Huur Tu      | `Throat-Singing`              |
| Imre Peemot       | `Throat-Singing`              |

Two albums append `;Classical` at album level — one of Rodrigo Rodriguez's, one of Toumani Diabate's — which is the whole reason declarations resolve nearest-first. The artist is settled once and the exception sits inside it.

**Settled.** Every album on this shelf is declared. Nothing here is read from a tag any more, which is what makes `list genres` on this path instant.

---

## 🏷️ Confirmed genres

The vocabulary in use. Reach for one of these before writing a new one.

| Genre                | Means                                                                       |
|----------------------|-----------------------------------------------------------------------------|
| `(AUS) Didgeridoo`   | Aboriginal Australian didgeridoo, solo or with percussion                   |
| `(CHN) Classical`    | Chinese art music — court, literati, and reconstructions of it              |
| `(GIN) Djembe`       | Guinean-style Malinké djembe over a dunun ensemble                          |
| `(JPN) Koto`         | Japanese zither, traditional or contemporary repertoire                     |
| `(JPN) Shakuhachi`   | Japanese end-blown bamboo flute, Zen and folk repertoire                    |
| `(MLI) Kora`         | Malian kora, the 21-string Mande harp-lute                                  |
| `Abstract Rap`       | Collaged, dusty and non-linear; the beat is the subject                     |
| `Alternative Rap`    | Producer-auteurs whose catalogue changes shape by album — range is the signature |
| `Atlanta Trap`       | 808s, fast hi-hats, sparse melodic hooks and heavy ad-libs, 130–140 BPM     |
| `BASED`              | No documented term fits the catalogue at all — the shelf's one invented name |
| `Chicago Drill`      | Sparse, dark and mid-tempo — the 2012 original                              |
| `Classical`          | Western art music — Bach, Mozart, the standard repertoire                   |
| `Cloud Rap`          | Hazy, sung, reverb-drenched; texture where the drums would be               |
| `Conscious Rap`      | Album-length and socially serious — the record is an argument               |
| `Experimental Rap`   | Abrasive and noisy, with song structures that do not resolve                |
| `G-Funk`             | P-Funk basslines and whining synth leads, West Coast, early 90s             |
| `Gangsta Rap`        | First-person street and crime narration carrying the record                 |
| `Generic Trap`       | Trap with no scene of its own                                               |
| `Horrorcore`         | Horror imagery and the Three 6 Mafia lineage                                |
| `Indigenous`         | Minority or first peoples' music, any continent                             |
| `Jazz Rap`           | Loose, walking, breathing. The drums serve the groove                       |
| `Mande`              | The West African Mande tradition — kora, djembe, ngoni, balafon             |
| `Modern Boom Bap`    | Boom bap from artists who debuted after 2000, revivalists included          |
| `Neo Soul`           | Live-band soul with hip-hop rhythm and jazz phrasing, 1995 onward           |
| `New York Drill`     | Sliding 808 and skipping hi-hat out of UK drill, New York from 2018         |
| `Northern Soul`      | Uptempo 60s soul, named for the English clubs that championed it            |
| `OG Boom Bap`        | Hard chopped drums on the beat — the East Coast golden-age originals        |
| `Progressive Soul`   | Album-length, socially serious soul — the early-70s turn                    |
| `Psychedelic Rap`    | Drugged and reverbed, texture chosen over impact                            |
| `Psychedelic Soul`   | Wah-wah, fuzz and extended arrangements, late 60s into the 70s              |
| `Rage`               | Distorted synth leads, blown-out mix, punk energy                           |
| `Southern Rap`       | Dungeon Family funk and live-band soul                                      |
| `Southern Soul`      | Gospel-derived vocal over Memphis and Muscle Shoals horns                   |
| `Throat-Singing`     | Overtone singing — Tuvan khoomei, Mongolian khöömii, Sardinian tenores, kin |
| `Trap Metal`         | Trap fused with metal and hardcore — screamed vocals, guitars, doom         |
| `Uptown Soul`        | Arranged, pop-facing soul — New York rather than the South                  |

**On `Throat-Singing` carrying no country.** Settled, not open: the technique crosses far too many for one to lead — Tuva, Mongolia, Altai, Khakassia, Tibet, Sardinia, the Xhosa, the Inuit. It is the umbrella, so it leads, and a country follows only if one ever earns it: `Throat-Singing;(Tuva)`, `Throat-Singing;(MNG)`. Nothing needs restructuring when the second tradition arrives.

**On `Mande` as an umbrella.** The kora and the djembe are Mande instruments, not Malian or Guinean ones — Mali, Guinea, Senegal, Gambia and Guinea-Bissau all play them — but the styles genuinely differ, Guinean djembe having come through Sékou Touré's state ensembles into something more arranged than Malian. So the tradition leads and the country says which style: `Mande;(GIN) Djembe`, `Mande;(MLI) Kora`. Nothing is lost by having no kora-wide entry, since the kora is played nowhere outside Mande cultures anyway, and `Mande` gathers the ngoni and balafon players besides.

**Not yet needed: `Griot`.** A social role rather than an instrument or a place — hereditary praise-singers and historians across the Mande world, playing kora, ngoni or balafon by family. Toumani Diabate was one, of a line he counted at seventy-one generations; Mamady Keita was not, being a djembefola from outside the caste. It would earn its place the day two griots of different instruments are on the shelf, which is one more than there are.

**On dropping the `Soul - ` prefix.** Soul was once tagged `Soul - Southern`, `Soul - Psychedelic` so the family would sort as a block. It now reads the way the world writes it — `Southern Soul`, `Psychedelic Soul`, `Neo Soul` — because the folder tree already groups the family. The cost is that `list genres` scatters the family across the alphabet, so the tree is where you look.

**Rap neither reverses nor prefixes, because nesting already does that job.** `Atlanta Trap`, not `Trap Atlanta` and not `Rap - Atlanta Trap`: the folder tree groups the family, so the name is free to stay exactly the way the world writes it. The cost is that `list genres`, sorting by value, no longer clusters the family — `Atlanta Trap` sorts under A and `Rage` under R — so the tree is where you look. Soul makes the same trade.

**No bare `Trap`, `Drill` or `Boom Bap` tag exists.** Those three are parent folders holding no artists, so nothing ever carries their name. A trap artist with no scene reads `Generic Trap`.

---

## 🔍 Keeping it honest

`rapt list genres -p <path>` sorts by value, so a convention that drifted shows itself: `(JP) Shakuhachi` lands directly above `(JPN) Shakuhachi`. No fuzzy matching, no threshold — sorting is the whole mechanism. Each genre names the artists carrying it, which turns a wrong count into a folder to go and edit.

Declarations live in `.genre` files: one genre, one line, nearest wins, never read from above the path given. `tags genre --force` clears every declaration beneath a path and writes one, which is how a convention gets rolled out when it changes.

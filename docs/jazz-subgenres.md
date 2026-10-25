# docs/jazz-subgenres.md

# Jazz

How the Jazz shelf is laid out and which subgenres it uses. The shared conventions (`;` separator, ISO codes, plain ASCII) are in [genres.md](genres.md); placing an artist follows the procedure in [rap-subgenres.md](rap-subgenres.md), with the differences below.

**Status: draft.** The vocabulary is from memory. A term is confirmed when an artist's lookup (procedure step 1) has used it, and this page grows one artist at a time.

---

## 🗂️ Layout

```
Jazz/
└── (USA) - Herbie Hancock - [54 • …]/    ← the biggest lane stays at the root
    ├── 00. <Subgenre>/                    ← one folder per other lane
    └── 00. <Subgenre>/
```

- **Flat under `Jazz/`.** Country is the 3-letter prefix (ISO alpha-3, the artist's own country), not a folder. The prefix sorts artists by country by itself.
- **The subgenre lives inside the artist.** Rap and Soul put it at the top because one artist gets one answer there. A jazz artist plays several over a career, and filing them under each would split one discography into several artists, each with its own numbering, label and count.
- **One lane per stretch of albums.** The biggest lane stays at the root; every other lane gets a `00. <Subgenre>` folder. An artist with one lane has no `00.` folders.
- **A lane earns its folder at three albums.** With fewer, the album takes its own `.genre`.
- **Numbering is one run by year across all lanes**, so an artist's index stays chronological whatever folder an album sits in.

## 🏷️ Tags

The Genre is `<Subgenre>;(XXX)` — `Hard Bop;(USA)`. A lane's `.genre` holds the full string, since the nearest `.genre` wins and nothing merges: the place repeats in each lane.

- **Names are the terms as people say them.** `Hard Bop`, `Free Jazz`; no `Jazz - ` prefix.
- **The place part says where the music is from.** Usually that is the folder's prefix, and where it isn't, that is on purpose: Akalé Wubé is `(FRA)` on the folder and an Ethiopian-repertoire album reads `…;(Africa);(ETH)`.
- **`(Africa)` leads the country** for African music, as `Mande` leads `(GIN)`: `Jazz Fusion;(Africa);(NGA)`. No other continent has one until it is browsed by.

## 📚 Vocabulary

Draft. Reuse one of these before inventing another.

| Folder / tag      | Means                                                           |
|-------------------|-----------------------------------------------------------------|
| `Bebop`           | Fast, virtuosic small-group jazz, mid-1940s on                  |
| `Cool Jazz`       | Relaxed and restrained, late 1940s into the 50s                 |
| `Hard Bop`        | Bebop with blues and gospel weight, 1950s                       |
| `Post-Bop`        | 1960s acoustic jazz that extends bop without going modal or free |
| `Modal Jazz`      | Scales and modes in place of chord changes                      |
| `Free Jazz`       | No fixed harmony or meter                                       |
| `Spiritual Jazz`  | Devotional, modal and free-leaning, late 1960s into the 70s     |
| `Soul Jazz`       | Groove-first, blues and gospel, often organ-led                 |
| `Jazz Fusion`     | Jazz with rock and electric instruments, 1970s on               |
| `Jazz-Funk`       | Funk rhythm with jazz harmony, 1970s on                         |

## 📋 One artist at a time

1. Look up the documented genres for the artist (Wikipedia, RYM, Album of the Year), as in the rap procedure. Discard regional and era terms.
2. List the albums by year, and take each album's documented genres from its own page.
3. Give each album one lane. Merge neighbours that share one.
4. The biggest lane is the root; any other with three or more albums gets a `00.` folder.
5. Write the `.genre` files, then add the artist below.

## ✅ Settled artists

None yet.

## ❓ Open

- **Shelf edges:** Fela Kuti, Osamu Kitajima and Shigeo Sekito may belong to a different shelf.
- **Ethiopia:** a documented Ethiopian jazz term may cover the whole group in one tag. Check it on the first Ethiopian artist.

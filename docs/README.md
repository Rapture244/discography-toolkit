# Choosing a genre and subgenre

Some main genres are too wide to browse as one block. Jazz alone holds dozens of subgenres, and one artist can cross several of them. Miles Davis recorded bebop, cool jazz, hard bop, post-bop and jazz fusion, so "Jazz" says little about which of his albums I want to hear. These pages help me pick the subgenre when I file an album.

They don't decide anything. I listen to the music and make the call. The pages give me the list of subgenres worth using, what each one sounds like, and how to tell two close ones apart.

---

## 🗂️ The two folders

The music lives in two places, and a subgenre does a different job in each.

| | `DISCOGRAPHY` | `PLAYLIST` |
|---|---|---|
| **Path** | `D:\Data (D)\MUSIC\DISCOGRAPHY` | `D:\Data (D)\MUSIC\PLAYLIST` |
| **What it is** | The whole library, on the hard drive | The music I keep for listening, copied to the 500 GB microSD in my phone |
| **What goes in** | An artist's entire discography | The albums I picked after listening to that discography |
| **Format** | FLAC when I can get it, otherwise lossy | Mostly Opus converted from the FLAC, plus lossy files copied as they are |
| **For Jazz, sorted by** | Artist, then subgenre | Subgenre, then artist |

The last row is the one that matters here. `DISCOGRAPHY` keeps an artist whole, so the subgenres are `00.` folders inside the artist. `PLAYLIST` is for choosing what to hear, so the subgenre comes first and the artist appears once under each subgenre they played.

```
DISCOGRAPHY/Jazz/                          PLAYLIST/Jazz/
└── (USA) - Miles Davis - [64 • …]/        ├── Bebop/
    ├── 00. Bebop/                         │   └── (USA) - Miles Davis/
    ├── 00. Hard Bop/                      ├── Hard Bop/
    ├── 00. Jazz Fusion/                   │   └── (USA) - Miles Davis/
    └── 00. Post-Bop/                      ├── Jazz Fusion/
                                           │   └── (USA) - Miles Davis/
                                           └── Post-Bop/
                                               └── (USA) - Miles Davis/
```

An album can also leave its artist's main genre. Jun Fukamachi is a Jazz artist in `DISCOGRAPHY`, and his albums in `PLAYLIST` are spread over Jazz, Electronic, Ambient and Rock.

---

## 🎧 From download to phone

1. Download the artist's entire discography into `DISCOGRAPHY`.
2. Listen to it.
3. Give each album, or the artist, a subgenre. This is the step these pages help with.
4. Copy the albums I want to keep into `PLAYLIST`, under that subgenre.

`rapt playlist` then copies names and tags from `DISCOGRAPHY` to `PLAYLIST`. It never chooses a subgenre, and it leaves an album where I filed it.

---

## 📐 Rules every genre shares

**Major subgenres only.** A subgenre is there to make browsing easier, so a micro-genre folds into its closest big one. If I can't tell two subgenres apart by ear, they are one folder.

**Use a name that exists.** The name is the one people already use, written their way. It is `Southern Soul`, not `Soul - Southern`.

**Look it up, then listen.** Two independent sources agreeing on a subgenre is enough to use it. My own ear is also enough, and it wins when it disagrees with them.

**One album, one subgenre.** When two fit, the main one wins. Each page has tie-breaks for the pairs that are hard to separate.

**One good album is enough.** If it fits a subgenre on the page, that subgenre gets a folder, even for a single album.

**`00. Dump` is for the rest.** It holds albums I don't like, and albums not good enough to open a new subgenre for. A `✗` in front of a name means much the same.

**A start date is not an end date.** An album can't belong to a subgenre that didn't exist yet, but bebop can still be recorded today.

What changes between genres is whether the subgenre goes on the album or on the artist.

| Main genre | The subgenre goes on | Why |
|---|---|---|
| Jazz, Electronic, Rock | Each album | An artist moves between styles over a career |
| Rap, Soul | The artist | An artist mostly stays in one style, so the whole catalogue decides |
| Traditional Sounds | No subgenre | It is sorted by place, then artist |

---

## 📚 The pages

| Main genre | Page |
|---|---|
| Jazz | [jazz.md](jazz.md) |
| Rap | [rap-subgenres.md](rap-subgenres.md) |
| Soul | [soul-listening-guide.md](soul-listening-guide.md) |
| Electronic | [electronic-listening-guide.md](electronic-listening-guide.md) |
| Rock | [rock-listening-guide.md](rock-listening-guide.md) |
| Traditional Sounds | [genres.md](genres.md) |
| How to write the `Genre` tag | [genres.md](genres.md) |

The other main genres in the library, such as Ambient, Funk and Blues, have no page yet.

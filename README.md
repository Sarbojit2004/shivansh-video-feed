# shivansh-video-feed

Copies new YouTube videos and Shorts from the Shivansh Electronics channel (UCeKR41ugrfdbxmMDlr2TCJA)
to shivanshelectronics.in, once an hour (`.github/workflows/video-feed.yml`).

- Reads the channel's public RSS feed (15 newest uploads); no YouTube API key.
- Durations come from the official YouTube Data API v3 when the optional secret `YT_API_KEY` is set
  (never from youtube.com pages: YouTube's terms forbid automated access to the site itself).
- Actions → video-feed → Run workflow → "backfill" loads every older upload once (needs `YT_API_KEY`).
- Writes one Shopify metaobject `se_video` per video (handle fixed once created) and the newest-first index
  `se_video_index/main`. The theme renders `/pages/latest-videos`, `/pages/videos/<handle>`,
  VideoObject JSON-LD and the homepage notice from these.
- Website links in the description (`shivanshelectronics.in/products/...`, `/collections/...`) become buttons;
  product links also become product cards (`products` field).

Secrets (repo → Settings → Secrets and variables → Actions): `SHOPIFY_CLIENT_ID`, `SHOPIFY_CLIENT_SECRET`, optional `YT_API_KEY`
of the Dev Dashboard app "Video feed" installed on shivansh-elec (scopes read_metaobjects, write_metaobjects,
read_metaobject_definitions). The job gets a 24-hour token through the client-credentials grant on every run.

Manual run: Actions → video-feed → Run workflow (optionally list video IDs to rebuild those).

## Products shown with each video (2026-11-16)
- `products`: written by this job from the `shivanshelectronics.in/products/...` links in the YouTube description.
- `featured_products`: picked by hand from the models each video names. The job never writes this field, so the hourly run keeps it.
- The feed card shows both lists (description links first, duplicates skipped) as small product tiles; the video page shows up to 16.

## Strict product rule (2026-11-18, after the owner found wrong products)
- A product shows only when the video NAMES that exact model. No brand-only, series-only or "representative" picks,
  and no stereo sets or pairs unless the title is about sets.
- New videos without product links: the job matches named models itself (title-named models win), only when the
  video is first added. If the store cannot be read, that video waits for the next run instead of being saved empty.
- Hand-corrected 2026-11-18: Diamond x3 and Alchemy x2 (stereo sets removed), KASPER (15 named models),
  FONESTAR (12 named models), Mojave (MA-37, MA-D; the store has MA-1000DS, not MA-1000, so it is left out).

## Laptop backup trigger (2026-11-18)
See laptop-trigger/README.md: every 30 min while the laptop is on, skips if a sync succeeded <20 min ago; how to pause/remove.

## Public since 2026-12-08
The private project shared the account's 2,000 free Actions minutes a month; they ran out on 4 December 2026 and every sync was
refused. Public projects are not charged. The Shopify keys stay in the project's encrypted secrets. Never commit keys, phone
numbers or email addresses here. GitHub pauses schedules of public projects after 60 days without commits; the laptop trigger
switches the job back on.

## Removed videos
- 2026-12-19: MOTU Universe Short (lcEcp296gxs, handle 17-december-2026-lcecp296gxs) deleted by owner request; excluded in overrides.json (exclude: true) so the job never re-adds it.

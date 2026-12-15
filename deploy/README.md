# Streak Keeper deployment

This is a single-user server. It keeps one shared habit list. Anyone who can open the page sees and edits those same habits. Two devices are two views for one person, not two accounts.

The page is still a single static file. These files add an optional loopback server that stores habits on disk. The installer does not use sudo and does not change any other service.

By default there is no login and the server listens on `127.0.0.1` only. Set `STREAK_KEEPER_TOKEN` before publishing the port. Any published port, including Tailscale Serve or a reverse proxy, requires that token. Loopback without a token remains the default. See [Access token](#access-token).

A browser that has never reached the server keeps its own storage when the server is not running. A `401` from a server that requires a token is not treated as "server down" and does not open a separate browser copy. Once a browser has used the server it will not silently switch stores when the server is unreachable; it asks to reconnect instead. A connection that drops during a visit keeps the unsaved changes queued and retries them.

Check-offs from two devices are merged by habit revision. Different days both stay. The same day keeps whichever save landed last. A check-off does not bring back a habit that was deleted.

## Layout

| Path | Role |
| --- | --- |
| `deploy/streak-keeper-serve.py` | App and `/api` server |
| `deploy/streak-keeper-backup.sh` | Daily gzip of the habit store |
| `deploy/streak-keeper.service` | User service unit |
| `deploy/streak-keeper-backup.service` | Oneshot backup unit |
| `deploy/streak-keeper-backup.timer` | Daily timer (`OnCalendar=daily`, `Persistent=true`) |
| `deploy/install.sh` | Fills in this checkout path and installs the user units |

## Install

From the checkout:

```sh
./deploy/install.sh
```

The script is safe to run again. It substitutes this checkout for `__REPO__` in the unit files, installs them mode `0644` into `~/.config/systemd/user`, runs `systemctl --user daemon-reload`, enables and restarts `streak-keeper.service`, and enables `streak-keeper-backup.timer`.

The app then listens on `127.0.0.1:8787`. Override the bind with `STREAK_KEEPER_HOST` and `STREAK_KEEPER_PORT` in the unit if you need a different loopback port. `localhost`, `127.0.0.0/8`, and `::1` are loopback. `0.0.0.0`, `::`, and any other address are not. The process refuses to start on a non-loopback address unless `STREAK_KEEPER_TOKEN` is set, and it does that before creating the data directory or listening.

Optional Tailscale Serve, tailnet only:

```sh
tailscale serve --bg --https=8444 http://127.0.0.1:8787
```

## Uninstall

This stops the app and the backup timer. It leaves the habit store and the backup files in place.

```sh
systemctl --user disable --now streak-keeper.service streak-keeper-backup.timer
rm -f ~/.config/systemd/user/streak-keeper.service \
  ~/.config/systemd/user/streak-keeper-backup.service \
  ~/.config/systemd/user/streak-keeper-backup.timer
systemctl --user daemon-reload
```

## Data

The store lives outside the checkout, so `git clean`, a re-clone, or deleting the checkout does not destroy habits. The default directory is `${XDG_DATA_HOME:-~/.local/share}/streak-keeper/data` (`data.json`, mode `600`, directory mode `700`). Set `STREAK_KEEPER_DATA_DIR` to use another directory. Each successful write also leaves the previous file as `data.json.bak` beside it.

Each habit has a server revision. The page sends the revision it last saw. If another save landed first, the server answers `409` with the current habit, and the page applies the pending change onto that copy and retries. A queued change is kept until that succeeds.

If `data.json` is unreadable or fails its version check, the server renames it to `data.json.corrupt-<UTC timestamp>` (adding a numeric suffix if that name is taken), logs that path without the file contents, and continues from a valid `data.json.bak`. The restored file is mode `600`. If the live file is only missing, a valid backup is installed as the live store. If both the live file and the backup are missing, a new install creates an empty store. If the live file is damaged and the backup is missing or damaged too, the damaged files stay in place and the server does not replace them with an empty store.

## Backups

By default archives go to `${XDG_DATA_HOME:-~/.local/share}/streak-keeper/backups/YYYY-MM-DD.json.gz`. Set `STREAK_KEEPER_BACKUP_DIR` to use another directory. The timer runs once a day and keeps 30 daily files. Older files are deleted. If there is no store yet, the backup exits without failing. The directory is mode `700` and each archive is mode `600`.

## Restore

Stop the service, copy one dated snapshot over `data.json`, then start the service. The paths below are the defaults when `XDG_DATA_HOME` is unset.

```sh
systemctl --user stop streak-keeper.service
gzip -dc ~/.local/share/streak-keeper/backups/YYYY-MM-DD.json.gz > ~/.local/share/streak-keeper/data/data.json
chmod 600 ~/.local/share/streak-keeper/data/data.json
systemctl --user start streak-keeper.service
```

Replace `YYYY-MM-DD` with the snapshot to restore. If `XDG_DATA_HOME`, `STREAK_KEEPER_DATA_DIR`, or `STREAK_KEEPER_BACKUP_DIR` is set, use those directories instead.

## Access token

Leave the token unset on loopback. Set it when `STREAK_KEEPER_HOST` is not loopback, and whenever the port is published.

When `STREAK_KEEPER_TOKEN` is non-empty, every `/api/` request, including `/api/health`, must send `Authorization: Bearer <token>`. Missing and wrong tokens get the same `401`. The page asks for the token and stores it in this browser's `localStorage` only after an authenticated health check succeeds. A rejected token can be entered again. The static page itself is not authenticated.

This is a shared secret for the one habit list, not a per-person login. Script on this origin can read the value from browser storage. Do not put the token in the checkout, a habit file, a URL, or the committed unit file.

Keep it in a user drop-in with restrictive permissions:

```sh
mkdir -p ~/.config/systemd/user/streak-keeper.service.d
chmod 700 ~/.config/systemd/user/streak-keeper.service.d
install -m 600 /dev/null ~/.config/systemd/user/streak-keeper.service.d/token.conf
```

`token.conf`:

```ini
[Service]
Environment=STREAK_KEEPER_TOKEN=replace-with-a-long-random-secret
```

Then run `systemctl --user daemon-reload` and restart `streak-keeper.service`. Do not commit that file.

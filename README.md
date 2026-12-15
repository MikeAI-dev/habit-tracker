# Streak Keeper

A simple, private habit tracker. Create the habits you want to build, check them off each day, and watch your streaks grow on a dashboard, a GitHub-style year grid and a month calendar.

**Live app:** https://alikzi.github.io/habit-tracker/

![Streak Keeper dashboard](screenshots/dashboard.png)

- One tap to check off a habit for today
- Current and best streak for every habit
- A streak goal for each habit (e.g. 30 days in a row)
- A full year of check-ins per habit, like GitHub's contribution graph
- A month calendar for one habit or all of them together
- Confetti when you finish everything for the day
- Backup and restore, and optional cloud sync across devices
- Works on phone and computer, in light and dark mode

It's a single web page (`index.html`) with no build step and no server, so it's easy to host and there's nothing to maintain.

## Optional: self-hosting

The GitHub Pages app, and any other static copy, does not need a server. If you want one machine to store the habit list, see [deploy/README.md](deploy/README.md). That server is optional. It is single-user: anyone who can open it sees and edits the same habits.

---

## How to use it

### 1. Create a habit

Tap **+ New habit** in the top-right corner. Give it a name, optionally set a **streak goal** (type a number or tap a preset like 7, 21, 30, 66 or 100 days), pick a color, and tap **Add habit**.

<img src="screenshots/new-habit.png" alt="New habit form" width="420">

You can change a habit's name, goal or color later with **Edit** on its card. Use the **↑ ↓** arrows on a card to change the order of your habits.

### 2. Check off today's habits

The summary at the top of the dashboard shows today's date, a ring with how many habits you've done (e.g. **1/3**), and every habit with its current streak (the flame and number) and a **Done** or **Not done** label. Tap a habit to check it off, or tap again to undo.

![Today's checklist](screenshots/today.png)

You can also tap **Mark today done** on a habit's card. Each check-off plays a small sparkle, and when every habit is done the screen fills with confetti:

![Confetti when all habits are done](screenshots/celebration.png)

### 3. Follow your streak and goal

Each habit card shows:

- **Day streak:** how many days in a row you've done it. If you haven't checked in yet today, your streak still counts until midnight, and the card reminds you to keep it going.
- **Best streak:** your longest run ever.
- **Goal:** progress toward the streak goal you set, and how many days are left. Habits without a goal show **+ Set a streak goal**.
- **Year grid:** every day of the last 12 months. Each column is a week (Sunday at the top), filled squares are days you did it, and today has an outline. It opens on the most recent months; scroll left to see earlier ones. Tap any past square to fill in or undo that day.

<img src="screenshots/habit-card.png" alt="A habit card with streak, goal and year grid" width="520">

### 4. Look back in the calendar

Open **Calendar** at the top. Pick a single habit to see the days you did it filled in, with that month's stats (days done, completion, current and best streak, goal). Tap any past day to mark or unmark it.

![Calendar for one habit](screenshots/calendar-habit.png)

Pick **All habits** to see a colored dot for each habit done on each day. Days with an outline are **perfect days** (everything done). Tap a day to see and change what you did that day. Use **‹ ›** to move between months and **Today** to jump back.

![Calendar for all habits](screenshots/calendar-all.png)

### 5. Keep your data safe

At the bottom of the dashboard:

- **Download backup** saves a file with all your habits, goals and check-ins. Do this every so often and keep the file somewhere safe (Google Drive, iCloud, email).
- **Restore from file** loads a backup back in. It adds missing habits and fills in missing check-ins, and never removes anything you already have.
- **Recently deleted:** deleting a habit moves it here, where you can **Restore** it. It's only gone for good if you choose **Delete forever**.

![Backups and cloud sync](screenshots/backups.png)

### On your phone

Open the link in your phone's browser and use **Add to Home Screen** (Share menu on iPhone, ⋮ menu on Android) to get an app icon.

<img src="screenshots/phone.png" alt="Streak Keeper on a phone" width="300">

---

## Where your data is saved

- **By default: in your browser, on that device.** No account needed. Clearing your browser data erases it, and it doesn't show up on your other devices, so download backups.
- **Optional: cloud sync with your own free Firebase project.** You sign in with Google and your habits sync across your phone and computer. Choose **Set up cloud sync** at the bottom of the dashboard and follow the steps shown there (about 5 minutes).

Your habit data is never stored in this repository.

### Cloud sync: Firestore security rules

When setting up cloud sync, paste these on the **Firestore Database → Rules** tab and choose **Publish**. They let each signed-in person read and write only their own habits:

```
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    match /users/{userId}/{document=**} {
      allow read, write: if request.auth != null && request.auth.uid == userId;
    }
  }
}
```

Also add your site's domain (for example `alikzi.github.io`) under **Authentication → Settings → Authorized domains**.

---

## Hosting on GitHub Pages

1. In this repo, open **Settings → Pages**.
2. Under **Build and deployment**, set **Source** to **Deploy from a branch**.
3. Pick the **main** branch and the **/ (root)** folder, then **Save**.
4. After a minute or two the app is live at `https://<your-username>.github.io/<repo-name>/`.

Any other static host (Netlify, Vercel, Cloudflare Pages) works too: just serve the files in this repo.

## Files

| File | What it is |
| --- | --- |
| `index.html` | The whole app: layout, styles and code |
| `manifest.webmanifest`, `icon.svg` | App name and icon for **Add to Home Screen** |
| `screenshots/` | Images used in this README (sample habits, not real data) |
| `.nojekyll` | Tells GitHub Pages to serve the files as they are |

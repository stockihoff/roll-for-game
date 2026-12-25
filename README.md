# Roll for Game

Picks something to play from your Steam library, by rolling dice or answering four questions.

The page is `index.html`. Every day a GitHub Action fetches your library, saves it as `library.json` and publishes the page. Until then the page shows sample games.

## Setup

1. Make a public repo and put these files in it, on the `main` branch. Include the `.github` folder.
2. In the repo, go to **Settings > Pages** and set **Source** to **GitHub Actions**.
3. Get a key at <https://steamcommunity.com/dev/apikey>.
4. Go to **Settings > Secrets and variables > Actions > New repository secret**. Name it `STEAM_API_KEY` and paste in the key. Never put the key in a file.
5. Go to **Actions > Update library and publish > Run workflow**.

The first run looks up tags for every game, so it takes longest.

If the first run started before step 2, it fails at the last step. Run it again.

## Changing things

- **Another account:** change `STEAM_ID` in `.github/workflows/update.yml`.
- **Keep a game out of the public file:** `library.json` is public. Add a repository *variable* called `HIDE_APPIDS` with the games' app IDs, separated by commas. The app ID is the number in a game's store link. Do this before the first run, because old versions of the file stay in the repo's history.
- **Number of rerolls:** change `REROLLS` in `index.html`.
- **Genres on the dice:** change the `GENRE` list in `index.html`. It uses Steam's own tag names.

## If the library doesn't show up

Open the latest run under **Actions** and look for a warning. The usual causes are a mistyped key, or **Game details** not being Public in your Steam privacy settings.

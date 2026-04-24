# GitHub Upload Commands

## Option 1: Upload using GitHub website

1. Create a new GitHub repository.
2. Keep it Public or Private as you prefer.
3. Do not add README/gitignore/license on GitHub, because this project already has them.
4. Upload all files/folders from this project folder.
5. Commit changes.

## Option 2: Upload from Mac Terminal

```bash
cd /Users/nathdwar/Downloads/nifty-options-research-lab-github-ready

git init
git add .
git commit -m "Initial commit - NIFTY options research lab"

git branch -M main
git remote add origin https://github.com/YOUR_USERNAME/YOUR_REPO_NAME.git
git push -u origin main
```

Replace:

```text
YOUR_USERNAME
YOUR_REPO_NAME
```

## Important

Do not upload real files like:

```text
Credentials.json
zerodha_access_token.json
.env
*.parquet
*.csv
*.xlsx
```

They are blocked by `.gitignore`, but still verify before pushing.

import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from http.client import HTTPException
from typing import IO, List, Tuple
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ZIP_URL = 'https://api.github.com/repos/vancoder1/NarrateAI-webui/zipball/main'
USER_AGENT = 'NarrateAI-updater'
MAX_ZIP_SIZE = 100 * 1024 * 1024
TIMEOUT = 30
# Your audiobooks, logs and settings stay as they are
KEEP_FOLDERS = ('data', 'outputs', 'logs', '.venv', '.git')
KEEP_FILES = ('config/settings.json',)

class UpdateError(Exception):
    pass

def _open(url: str) -> IO[bytes]:
    request = Request(url, headers={'User-Agent': USER_AGENT})
    try:
        return urlopen(request, timeout=TIMEOUT)
    except HTTPError as e:
        if e.code in (403, 429):
            raise UpdateError('GitHub is limiting requests from your connection, try again in an hour.')
        raise
    except URLError as e:
        raise UpdateError(f"Can't reach GitHub, check your internet connection: {e.reason}")

def _download(url: str, path: str) -> None:
    size = 0
    with _open(url) as response, open(path, 'wb') as f:
        while chunk := response.read(64 * 1024):
            size += len(chunk)
            if size > MAX_ZIP_SIZE:
                raise UpdateError('The download is much bigger than NarrateAI should be, stopping.')
            f.write(chunk)

def _is_safe(name: str) -> bool:
    if os.path.isabs(name) or name.startswith('/') or os.path.splitdrive(name)[0]:
        return False
    return '..' not in name.split('/')

def _is_kept(path: str) -> bool:
    return path.split('/')[0] in KEEP_FOLDERS or path in KEEP_FILES

def _release_files(archive: zipfile.ZipFile) -> List[Tuple[zipfile.ZipInfo, str]]:
    safe = []
    for member in archive.infolist():
        if member.is_dir():
            continue
        if _is_safe(member.filename):
            safe.append(member)
        else:
            print(f"Skipping {member.filename}, it points outside the NarrateAI folder.")
    # The zip has one folder with everything inside, its name changes with the release
    tops = {member.filename.split('/')[0] for member in safe}
    if len(tops) != 1:
        raise UpdateError('The download does not look like NarrateAI.')
    return [(member, member.filename.split('/', 1)[1]) for member in safe if '/' in member.filename]

def _copy_release(zip_path: str, target: str) -> int:
    copied = 0
    with zipfile.ZipFile(zip_path) as archive:
        # Check the whole zip first so a broken one doesn't leave half the files replaced
        if archive.testzip() is not None:
            raise zipfile.BadZipFile('a file in it is damaged')
        for member, path in _release_files(archive):
            if _is_kept(path):
                continue
            destination = os.path.join(target, *path.split('/'))
            os.makedirs(os.path.dirname(destination), exist_ok=True)
            with archive.open(member) as source, open(destination, 'wb') as f:
                shutil.copyfileobj(source, f)
            # Keep start.sh and the others runnable
            if member.external_attr >> 16 & 0o111:
                os.chmod(destination, os.stat(destination).st_mode | 0o111)
            copied += 1
    return copied

def _update_with_git() -> None:
    print('Updating with git...')
    result = subprocess.run(['git', 'pull', '--ff-only'])
    if result.returncode != 0:
        raise UpdateError('git pull failed. If you changed files yourself, save them elsewhere and try again.')

def _update_from_github() -> None:
    # The same code git pull gets, so ZIP and git installs stay alike
    with tempfile.TemporaryDirectory() as tmp:
        zip_path = os.path.join(tmp, 'narrateai.zip')
        print('Downloading the latest NarrateAI from GitHub...')
        _download(ZIP_URL, zip_path)
        try:
            copied = _copy_release(zip_path, '.')
        except zipfile.BadZipFile:
            raise UpdateError('The download is damaged, try again later.')
    print(f"Updated {copied} files. Your audiobooks and settings are kept.")

def main() -> None:
    try:
        # In a git worktree .git is a file, not a folder
        if os.path.exists('.git') and shutil.which('git'):
            _update_with_git()
        else:
            _update_from_github()
    except (UpdateError, OSError, HTTPException) as e:
        print(f"Update failed: {e}")
        sys.exit(1)
    print("What's new gets installed the next time you start NarrateAI.")

if __name__ == '__main__':
    main()

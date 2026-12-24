"""Cloud history in the user's own Google Drive app folder (BLUEPRINT section 24, AGENTS.md hard rule 15).

drive.py   Drive REST calls, only inside appDataFolder
export.py  what is uploaded: a fixed list, gzip, and a check that no secret is inside
sync.py    the 5-minute job: decisions from the web page, uploads, Drive full, turn off, delete
"""

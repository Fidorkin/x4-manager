import sys
import getpass

from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parent.parent)
)

from modules.auth import save_password

username = "mks"

password = getpass.getpass("New password: ")
confirm = getpass.getpass("Confirm password: ")

if not 8 <= len(password) <= 256:
    sys.exit("Password must contain 8-256 characters")

if password != confirm:
    sys.exit("Passwords do not match")

save_password(username, password)

print("User:", username)
print("PASSWORD: OK")

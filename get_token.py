"""One-time helper, only needed if your Garmin account has two-step verification (MFA).

Run on your own computer:
    pip install garminconnect
    python get_token.py
It asks for your email, password and the MFA code, then prints a token blob.
Paste that blob into a GitHub secret called GARMIN_TOKENS. Nothing is sent anywhere
except Garmin's own login servers.
"""

import getpass

from garminconnect import Garmin

email = input("Garmin email: ").strip()
password = getpass.getpass("Garmin password: ")
api = Garmin(email=email, password=password, prompt_mfa=lambda: input("MFA code: ").strip())
api.login()
print("\nCopy everything on the next line into the GARMIN_TOKENS secret:\n")
print(api.client.dumps())

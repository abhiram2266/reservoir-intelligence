"""Download public daily dam water levels from India-WRIS (indiawris.gov.in, Government of India).

HOW TO RUN (inside India, normal internet, no login needed):
  1. Install Python from python.org (tick "Add Python to PATH").
  2. In a terminal:   pip install requests
  3. In a terminal:   python get_levels.py
  4. Send back the file it makes:   dam_levels.zip

If it stops, run it again: it continues where it left off. It only reads public dam levels. It sends nothing about you
or your computer other than a normal web request, and it only writes files in the folder "dam_levels" next to this script.
Request format learned from the MIT-licensed project https://github.com/iamsaswata/wrislib
"""
import gzip, json, os, sys, time, zipfile
from datetime import date, timedelta
from pathlib import Path

try:
    import certifi, requests
except ImportError:
    sys.exit("Please run this first:   pip install requests")

SITE = os.environ.get("WRIS_SITE", "https://indiawris.gov.in")
FIRST_YEAR, LAST_DAY = 2013, date(2025, 7, 31)      # satellites need 2013 on; the site's own record ends in July 2025
# "CWC" = national list. The others are state agencies; a name with no readings in the newest 6 pieces (18 months) is skipped.
AGENCIES = ["CWC", "Gujarat", "APWRIMS", "Gujarat SW GW", "Maharashtra SW", "Chhattisgarh SW", "Telangana SW", "Kerala SW", "Madhya Pradesh SW",
            "Tamil Nadu SW GW", "Rajasthan SW", "Goa", "Karnataka SW SF", "Odisha", "Jharkhand SW"]
HERE = Path(__file__).resolve().parent
OUT = HERE / "dam_levels"
# The site forgets to send this public certificate, so it is included here; the connection is still fully checked.
ISSUER = """
-----BEGIN CERTIFICATE-----
MIIGTDCCBDSgAwIBAgIQOXpmzCdWNi4NqofKbqvjsTANBgkqhkiG9w0BAQwFADBf
MQswCQYDVQQGEwJHQjEYMBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTYwNAYDVQQD
Ey1TZWN0aWdvIFB1YmxpYyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gUm9vdCBSNDYw
HhcNMjEwMzIyMDAwMDAwWhcNMzYwMzIxMjM1OTU5WjBgMQswCQYDVQQGEwJHQjEY
MBYGA1UEChMPU2VjdGlnbyBMaW1pdGVkMTcwNQYDVQQDEy5TZWN0aWdvIFB1Ymxp
YyBTZXJ2ZXIgQXV0aGVudGljYXRpb24gQ0EgRFYgUjM2MIIBojANBgkqhkiG9w0B
AQEFAAOCAY8AMIIBigKCAYEAljZf2HIz7+SPUPQCQObZYcrxLTHYdf1ZtMRe7Yeq
RPSwygz16qJ9cAWtWNTcuICc++p8Dct7zNGxCpqmEtqifO7NvuB5dEVexXn9RFFH
12Hm+NtPRQgXIFjx6MSJcNWuVO3XGE57L1mHlcQYj+g4hny90aFh2SCZCDEVkAja
EMMfYPKuCjHuuF+bzHFb/9gV8P9+ekcHENF2nR1efGWSKwnfG5RawlkaQDpRtZTm
M64TIsv/r7cyFO4nSjs1jLdXYdz5q3a4L0NoabZfbdxVb+CUEHfB0bpulZQtH1Rv
38e/lIdP7OTTIlZh6OYL6NhxP8So0/sht/4J9mqIGxRFc0/pC8suja+wcIUna0HB
pXKfXTKpzgis+zmXDL06ASJf5E4A2/m+Hp6b84sfPAwQ766rI65mh50S0Di9E3Pn
2WcaJc+PILsBmYpgtmgWTR9eV9otfKRUBfzHUHcVgarub/XluEpRlTtZudU5xbFN
xx/DgMrXLUAPaI60fZ6wA+PTAgMBAAGjggGBMIIBfTAfBgNVHSMEGDAWgBRWc1hk
lfmSGrASKgRieaFAFYghSTAdBgNVHQ4EFgQUaMASFhgOr872h6YyV6NGUV3LBycw
DgYDVR0PAQH/BAQDAgGGMBIGA1UdEwEB/wQIMAYBAf8CAQAwHQYDVR0lBBYwFAYI
KwYBBQUHAwEGCCsGAQUFBwMCMBsGA1UdIAQUMBIwBgYEVR0gADAIBgZngQwBAgEw
VAYDVR0fBE0wSzBJoEegRYZDaHR0cDovL2NybC5zZWN0aWdvLmNvbS9TZWN0aWdv
UHVibGljU2VydmVyQXV0aGVudGljYXRpb25Sb290UjQ2LmNybDCBhAYIKwYBBQUH
AQEEeDB2ME8GCCsGAQUFBzAChkNodHRwOi8vY3J0LnNlY3RpZ28uY29tL1NlY3Rp
Z29QdWJsaWNTZXJ2ZXJBdXRoZW50aWNhdGlvblJvb3RSNDYucDdjMCMGCCsGAQUF
BzABhhdodHRwOi8vb2NzcC5zZWN0aWdvLmNvbTANBgkqhkiG9w0BAQwFAAOCAgEA
YtOC9Fy+TqECFw40IospI92kLGgoSZGPOSQXMBqmsGWZUQ7rux7cj1du6d9rD6C8
ze1B2eQjkrGkIL/OF1s7vSmgYVafsRoZd/IHUrkoQvX8FZwUsmPu7amgBfaY3g+d
q1x0jNGKb6I6Bzdl6LgMD9qxp+3i7GQOnd9J8LFSietY6Z4jUBzVoOoz8iAU84OF
h2HhAuiPw1ai0VnY38RTI+8kepGWVfGxfBWzwH9uIjeooIeaosVFvE8cmYUB4TSH
5dUyD0jHct2+8ceKEtIoFU/FfHq/mDaVnvcDCZXtIgitdMFQdMZaVehmObyhRdDD
4NQCs0gaI9AAgFj4L9QtkARzhQLNyRf87Kln+YU0lgCGr9HLg3rGO8q+Y4ppLsOd
unQZ6ZxPNGIfOApbPVf5hCe58EZwiWdHIMn9lPP6+F404y8NNugbQixBber+x536
WrZhFZLjEkhp7fFXf9r32rNPfb74X/U90Bdy4lzp3+X1ukh1BuMxA/EEhDoTOS3l
7ABvc7BYSQubQ2490OcdkIzUh3ZwDrakMVrbaTxUM2p24N6dB+ns2zptWCva6jzW
r8IWKIMxzxLPv5Kt3ePKcUdvkBU/smqujSczTzzSjIoR5QqQA6lN1ZRSnuHIWCvh
JEltkYnTAH41QJ6SAWO66GrrUESwN/cgZzL4JLEqz1Y=
-----END CERTIFICATE-----
"""


def periods():
    """Three-month pieces, newest first."""
    out, d = [], date(FIRST_YEAR, 1, 1)
    while d <= LAST_DAY:
        n = date(d.year + (d.month + 3 > 12), (d.month + 2) % 12 + 1, 1)
        out.append((d, min(n - timedelta(days=1), LAST_DAY))); d = n
    return out[::-1]


def ask(s, agency, a, b):
    """Rows for one agency and period. Raises after 4 failed tries."""
    body = {"stnVal": {"Reporttype": "Level & Storage Timeseries", "View": "Admin", "Agencyname": agency, "Reservoir": "All", "Timestep": "Daily",
                       "Parent": "", "Child": "", "Startdate": a.isoformat(), "Enddate": b.isoformat()}}
    err = None
    for k in range(4):
        try:
            r = s.post(SITE + "/resdnlddata", json=body, timeout=(20, 240))
            if r.status_code == 200:
                j = r.json(); j = j.get("data") if isinstance(j, dict) else j
                return [x for x in (j or []) if isinstance(x, dict)]
            err = f"site answered {r.status_code}: {r.text[:100]}"
            if r.status_code == 500 and agency != "CWC": return []           # the site's usual reply for "no such data"
        except (requests.RequestException, ValueError) as e:
            err = f"{type(e).__name__}: {str(e)[:150]}"
        time.sleep(3 * (k + 1))
    raise RuntimeError(err)


def main():
    OUT.mkdir(exist_ok=True)
    ca = OUT / "certificates.pem"; ca.write_text(Path(certifi.where()).read_text(encoding="utf-8") + ISSUER, encoding="utf-8")
    s = requests.Session(); s.verify = str(ca)
    print("Checking the connection to", SITE, "...", flush=True)
    try: s.get(SITE + "/", timeout=30)
    except requests.RequestException as e:
        sys.exit(f"Could not open the site. It only works from inside India (turn off any VPN) and is sometimes down.\nDetail: {type(e).__name__}")
    P, failed, total = periods(), [], 0
    for ag in AGENCIES:
        empty = 0
        for a, b in P:
            f = OUT / f"{ag.replace(' ', '_')}_{a}_{b}.json.gz"
            if f.exists():
                rows = json.loads(gzip.decompress(f.read_bytes()))
            else:
                try: rows = ask(s, ag, a, b)
                except RuntimeError as e:
                    print(f"  {ag} {a}: failed ({e})", flush=True); failed.append((ag, str(a)))
                    if ag != "CWC" and len([x for x in failed if x[0] == ag]) >= 2: break
                    continue
                t = f.with_suffix(".part"); t.write_bytes(gzip.compress(json.dumps(rows, ensure_ascii=False).encode("utf-8"))); t.replace(f)
                time.sleep(1)                                                 # be gentle with the site
            total += len(rows); print(f"  {ag} {a} to {b}: {len(rows)} readings", flush=True)
            empty = empty + 1 if not rows else 0
            if ag != "CWC" and empty >= 6: print(f"  {ag}: no data, skipping the rest", flush=True); break
    with zipfile.ZipFile(HERE / "dam_levels.zip", "w") as z:
        for f in sorted(OUT.glob("*.json.gz")): z.write(f, f.name)
    print(f"\n{total} readings saved. Please send back this file:\n   {HERE / 'dam_levels.zip'}")
    if failed: print(f"{len(failed)} pieces failed. Running the script once more will try only those again.")


if __name__ == "__main__":
    main()

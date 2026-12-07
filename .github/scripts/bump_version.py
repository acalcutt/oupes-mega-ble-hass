# Bumps "version" in the integration's manifest.json and rolls the "## master" section of CHANGELOG.md into a new
# version section. Used by the "Create bump version PR" workflow (.github/workflows/bump-version.yml).
# Based on MediaRiffle's build/bump_version.py.
#
# Usage: python .github/scripts/bump_version.py <patch|minor|major|prepatch|preminor|premajor|prerelease> [preid]
# Writes the new version to $GITHUB_OUTPUT (version=...) when run on GitHub.
import datetime, glob, os, re, sys

version_type = sys.argv[1]
preid = sys.argv[2] if len(sys.argv) > 2 and sys.argv[2].strip() else 'rc'
changelog_path = 'CHANGELOG.md'

manifests = glob.glob('custom_components/*/manifest.json')
if len(manifests) != 1:
    raise RuntimeError(f"Expected one custom_components/*/manifest.json, found {manifests}")
manifest_path = manifests[0]


# Keep each file's BOM and line endings as they are.
def read_text(path):
    raw = open(path, 'rb').read()
    bom = raw.startswith(b'\xef\xbb\xbf')
    newline = '\r\n' if b'\r\n' in raw else '\n'
    return raw.decode('utf-8-sig').replace('\r\n', '\n'), bom, newline


def write_text(path, text, bom, newline):
    with open(path, 'w', encoding='utf-8-sig' if bom else 'utf-8', newline=newline) as f:
        f.write(text)


manifest, manifest_bom, manifest_nl = read_text(manifest_path)
m = re.search(r'"version"\s*:\s*"([^"]+)"', manifest)
if not m:
    raise RuntimeError(f'Could not find "version" in {manifest_path}')
current = m.group(1).strip()
print(f"Current version: {current}")

pre_match = re.match(r'^(\d+)\.(\d+)\.(\d+)-(.+?)\.(\d+)$', current)
rel_match = re.match(r'^(\d+)\.(\d+)\.(\d+)$', current)
if pre_match:
    major, minor, patch = int(pre_match.group(1)), int(pre_match.group(2)), int(pre_match.group(3))
    pre_tag, pre_num, is_pre = pre_match.group(4), int(pre_match.group(5)), True
elif rel_match:
    major, minor, patch = int(rel_match.group(1)), int(rel_match.group(2)), int(rel_match.group(3))
    pre_tag, pre_num, is_pre = None, 0, False
else:
    raise RuntimeError(f"Unrecognised version format: {current}")

if version_type == 'patch':
    new_version = f"{major}.{minor}.{patch}" if is_pre else f"{major}.{minor}.{patch + 1}"
elif version_type == 'minor':
    new_version = f"{major}.{minor}.0" if is_pre else f"{major}.{minor + 1}.0"
elif version_type == 'major':
    new_version = f"{major}.0.0" if is_pre else f"{major + 1}.0.0"
elif version_type == 'prepatch':
    new_version = f"{major}.{minor}.{patch + 1}-{preid}.1"
elif version_type == 'preminor':
    new_version = f"{major}.{minor + 1}.0-{preid}.1"
elif version_type == 'premajor':
    new_version = f"{major + 1}.0.0-{preid}.1"
elif version_type == 'prerelease':
    new_version = f"{major}.{minor}.{patch}-{pre_tag}.{pre_num + 1}" if is_pre else f"{major}.{minor}.{patch + 1}-{preid}.1"
else:
    raise RuntimeError(f"Unknown version type: {version_type}")
print(f"New version: {new_version}")

# ── CHANGELOG.md ─────────────────────────────────────────────────────────────
if not os.path.exists(changelog_path):
    raise RuntimeError("CHANGELOG.md is missing; add a '## master' section listing the changes to release")
changelog, changelog_bom, changelog_nl = read_text(changelog_path)

PLACEHOLDER = '_...Add new stuff here..._'

# Only the "## master" section is touched: everything after it is released history.
m_master = re.search(r'^## master\n(.*?)(?=^## |\Z)', changelog, re.M | re.S)
if not m_master:
    raise RuntimeError("CHANGELOG.md has no '## master' section to release")
old_master = m_master.group(1)

# what this version releases: master's lines without the placeholders, and without headings left empty
body = re.sub(r'^[-*] ' + re.escape(PLACEHOLDER) + r'[ \t]*\n?', '', old_master, flags=re.M)
lines = body.split('\n')
kept = []
for n, line in enumerate(lines):
    if line.startswith('### '):
        following = next((l for l in lines[n + 1:] if l.strip()), '')
        if not following or following.startswith('### '):
            continue  # a heading with nothing under it
    kept.append(line)
body = re.sub(r'\n{3,}', '\n\n', '\n'.join(kept)).strip('\n')
if not re.search(r'^\s*[-*] \S', body, re.M):
    raise SystemExit("Nothing under '## master' in CHANGELOG.md to release: add the changes there first.")

# the new "## master" keeps the old one's layout: its ### headings (if any) and bullet character
headings = re.findall(r'^### [^\n]+$', old_master, re.M)
bullet = (re.search(r'^([-*]) ', old_master, re.M) or re.match('(-)', '-')).group(1)
if headings:
    master_section = '## master\n' + ''.join(f'{h}\n{bullet} {PLACEHOLDER}\n\n' for h in headings)
else:
    master_section = f'## master\n\n{bullet} {PLACEHOLDER}\n\n'

today = datetime.date.today().isoformat()
released = f'## {new_version} - {today}\n\n{body}\n\n'
changelog = changelog[:m_master.start()] + master_section + released + changelog[m_master.end():]

# write both only now, so a refused bump changes nothing
manifest = manifest[:m.start(1)] + new_version + manifest[m.end(1):]
write_text(manifest_path, manifest, manifest_bom, manifest_nl)
print(f"Updated {manifest_path}")
write_text(changelog_path, changelog, changelog_bom, changelog_nl)
print("Updated CHANGELOG.md")

if os.environ.get('GITHUB_OUTPUT'):
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
        f.write(f"version={new_version}\n")

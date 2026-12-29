"""Rewrites the upstream-contributions block of README.md from the GitHub search API."""
import json, os, re, urllib.parse, urllib.request

USER = "BiNeurale"
README = "README.md"
# Repos not worth showing (old coursework, unrelated reports).
EXCLUDE = {"chiragchander/MONOPOLY-project", "MetaMask/eth-phishing-detect"}
# Reports filed outside GitHub: (project, label, url, summary, GitHub owner used for the logo).
EXTERNAL_REPORTS = [
    ("Wine", "59803", "https://bugs.winehq.org/show_bug.cgi?id=59803",
     "WoW64 debugger break-in, reproducer + Windows 11 reference", "wine-mirror"),
    ("Wine", "60719", "https://bugs.winehq.org/show_bug.cgi?id=60719",
     "Schannel `DecryptMessage` ignores TLS `close_notify`", "wine-mirror"),
    ("FreeBSD", "302652", "https://bugs.freebsd.org/bugzilla/show_bug.cgi?id=302652",
     "libm `pow()`: errors of several hundred ulp for x close to 1 and huge y, with patch", "freebsd"),
]
LOGOS_MAX = 20
START, END = "<!-- contributions:start -->", "<!-- contributions:end -->"


def get(url):
    req = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json"})
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def repo_of(it):
    return it["repository_url"].split("/repos/")[1]


def search(q):
    url = "https://api.github.com/search/issues?per_page=100&sort=created&q=" + urllib.parse.quote(q)
    return [i for i in get(url)["items"] if repo_of(i) not in EXCLUDE]


_stars = {}
def stars(repo):
    if repo not in _stars:
        try:
            _stars[repo] = get("https://api.github.com/repos/" + repo)["stargazers_count"]
        except Exception:
            _stars[repo] = 0
    return _stars[repo]


def by_reach(items):
    # Biggest projects first, newest first within a project.
    return sorted(items, key=lambda i: (-stars(repo_of(i)), -i["number"]))


def kstars(n):
    return f"{n / 1000:.1f}k".replace(".0k", "k") if n >= 1000 else str(n)


def landed(it):
    """Commit that closed an unmerged PR if we authored it (projects importing PRs, e.g. Meta), else None."""
    url = f"https://api.github.com/repos/{repo_of(it)}"
    for e in get(f"{url}/issues/{it['number']}/events?per_page=100"):
        if e["event"] == "closed" and e.get("commit_id"):
            c = get(f"{url}/commits/{e['commit_id']}")
            if (c.get("author") or {}).get("login") == USER:
                return c["sha"]
    return None


def shipped(it):
    """First stable release containing a merged PR, as a markdown suffix ("" if none yet)."""
    r = repo_of(it)
    try:
        if it.get("landed"):
            sha, when = it["landed"], it["closed_at"]
        else:
            pr = get(f"https://api.github.com/repos/{r}/pulls/{it['number']}")
            sha, when = pr["merge_commit_sha"], pr["merged_at"]
        rels = [x for x in get(f"https://api.github.com/repos/{r}/releases?per_page=30")
                if not x["draft"] and not x["prerelease"] and x["published_at"] > when]
        for rel in sorted(rels, key=lambda x: x["published_at"]):
            cmp = get(f"https://api.github.com/repos/{r}/compare/{rel['tag_name']}...{sha}")
            # "behind"/"identical": the merge commit is an ancestor of the tag.
            if cmp["status"] in ("behind", "identical"):
                return f" · 📦 shipped in [{rel['tag_name']}]({rel['html_url']})"
    except Exception:
        pass
    return ""


def line(it):
    # A closed-completed issue means upstream fixed what we reported.
    fixed = " ✅ fixed upstream" if it["state"] == "closed" and "pull_request" not in it else ""
    if it.get("landed") or it.get("pull_request", {}).get("merged_at"):
        fixed = shipped(it)
    r = repo_of(it)
    return (f"- **[{r}](https://github.com/{r})** <sub>★ {kstars(stars(r))}</sub> · "
            f"[#{it['number']}]({it['html_url']}) — {it['title']}{fixed}")


def badge(label, value, color):
    return f"![{value} {label}](https://img.shields.io/badge/{label.replace(' ', '%20')}-{value}-{color}?style=for-the-badge)"


prs = f"is:pr author:{USER} -user:{USER}"
imported = search(prs + " is:closed is:unmerged")
for i in imported:
    i["landed"] = landed(i)
merged = by_reach(search(prs + " is:merged") + [i for i in imported if i["landed"]])
open_ = by_reach(search(prs + " is:open"))
pr_repos = {repo_of(i) for i in merged + open_}
# Issues are shown only where no PR of ours already tells the story, and never if declined.
issues = by_reach([i for i in search(f"is:issue author:{USER} -user:{USER}")
                   if repo_of(i) not in pr_repos
                   and (i["state"] == "open" or i.get("state_reason") == "completed")])

projects = pr_repos | {repo_of(i) for i in issues} | {p for p, *_ in EXTERNAL_REPORTS}
reports = len(issues) + len(EXTERNAL_REPORTS)
summary = " ".join([badge("projects", len(projects), "0969da"), badge("merged", len(merged), "1a7f37"),
                    badge("in review", len(open_), "9a6700"), badge("bug reports", reports, "6e7781")])

# Logo wall: one avatar per organisation, biggest projects first.
seen, logos = set(), []
for it in by_reach(merged + open_ + issues):
    r = repo_of(it)
    if r.split("/")[0] not in seen:
        seen.add(r.split("/")[0])
        logos.append((r, f"https://github.com/{r}", r.split("/")[0]))
for p, n, u, _, owner in EXTERNAL_REPORTS:
    if owner not in seen:
        seen.add(owner)
        logos.append((p, u, owner))
wall = " ".join(f'<a href="{u}" title="{t}"><img src="https://github.com/{o}.png?size=80" width="44" height="44" '
                f'alt="{t}"></a>' for t, u, o in logos[:LOGOS_MAX])

parts = [summary, "", wall, "", "### ✅ Merged", "", *([*map(line, merged)] or ["- none yet"]), ""]
if open_:
    parts += ["### 🔍 In review", "", *map(line, open_), ""]
parts += ["### 🐞 Bug reports", "", *map(line, issues),
          *(f"- **{p}** · [{n}]({u}) — {s}" for p, n, u, s, _ in EXTERNAL_REPORTS), ""]
block = "\n".join([START, "", *parts, END])

text = open(README, encoding="utf-8").read()
new = re.sub(re.escape(START) + ".*?" + re.escape(END), lambda _: block, text, flags=re.S)
if new != text:
    open(README, "w", encoding="utf-8").write(new)

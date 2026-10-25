from datetime import datetime, timedelta, timezone

from github import summarize

now = datetime.now(timezone.utc)
ev = lambda repo, ago, t="PushEvent": {"type": t, "repo": {"name": "me/" + repo}, "created_at": (now - timedelta(hours=ago)).strftime("%Y-%m-%dT%H:%M:%SZ")}
events = [ev("a", 1), ev("a", 2), ev("b", 3), ev("c", 1, "WatchEvent"), ev("old", 100)]
prs = [{"title": "Add x"}, {"title": "[Snyk] Fix"}, {"title": "[Snyk] Upgrade"}]
assert summarize(events, prs, now - timedelta(hours=10)) == ({"a": 2, "b": 1}, 1, 2)  # only recent pushes; Snyk PRs counted apart
print("github ok")

"""SLDs excluded when merging work items that share a website SLD.

Before the agents run, work items whose ASNs share a website second-level
domain (SLD) are merged into one work item. The 33 SLDs below belong to
generic hosting, CDN, code-hosting and social media platforms that unrelated
ASNs share, so they never cause a merge. Copied verbatim from the production
pipeline (the production set also contains the empty string, for URLs without
an SLD).
"""

from typing import FrozenSet

STOP_SLDS: FrozenSet[str] = frozenset({
    # Generic names
    "web",
    # CDN / cloud / hosting
    "cloudflare", "akamai", "fastly", "amazonaws", "azure",
    "cloudfront", "googleusercontent", "google", "gstatic",
    # Hosting / registrar / parking
    "godaddy", "namecheap", "wordpress", "blogspot", "wix",
    "squarespace", "weebly", "shopify",
    # Generic/government portals often shared by unrelated ASNs
    "github", "gitlab", "bitbucket", "peeringdb", "nic",
    # Social Media
    "linkedin", "facebook", "twitter", "instagram", "youtube", "tiktok", "t", "x", "reddit", "pinterest",
})

assert len(STOP_SLDS) == 33

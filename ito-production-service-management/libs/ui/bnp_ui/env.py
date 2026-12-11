"""Where a screen runs, seen at a glance (0.12.0): the tab icon, the tab title, a band above the appbar and a badge in it.

Bruno, 26/10/2026: "on a beaucoup d'applications et d'environnements, j'aimerais mieux les distinguer". The mark is
read from two things only: the kind of the application ([tool.bnp-ui] kind, "proto" or "app") and its environment,
the ENVIRONMENT of the server as bnp-shared reads it (settings.env: dev, demo, uat or prod). A prototype is a prototype
on every server; an application is marked by its environment, and production shows nothing but its green icon.

    mark = bnp_ui.env.mark("app", settings.env)
    <title>{{ mark.title("GovCo") }}...</title>
    <link rel="icon" href="{{ base }}/static/{{ mark.icon }}?v={{ stamp }}">
    {% if mark.banner %}<div class="env-banner {{ mark.css }}">{{ mark.banner }}</div>{% endif %}
    {% if mark.label %}<span class="env-badge {{ mark.css }}">{{ mark.label }}</span>{% endif %}

The colours are tokens of the group Environnements (--env-*), the icons are written by python -m bnp_ui.icon.
"""

from __future__ import annotations

from typing import NamedTuple

KINDS = ("app", "proto")
ENVIRONMENTS = ("dev", "demo", "uat", "prod")  # settings.env of bnp-shared


class Mark(NamedTuple):
    key: str  # proto, dev, demo, uat or prod
    label: str  # the badge and the start of the tab title; empty in production
    icon: str  # the file of the tab icon, in the static folder of the application
    banner: str  # the sentence of the band above the appbar (English, like the screens); empty in production

    @property
    def css(self) -> str:
        """The class of the band and of the badge: env-dev, env-uat..."""
        return "env-" + self.key

    def title(self, name: str) -> str:
        """The tab title: "DEV - GovCo", the name alone in production."""
        return "%s - %s" % (self.label, name) if self.label else name


MARKS = {
    "proto": Mark("proto", "PROTO", "favicon.svg", "Prototype - fictitious data, not every feature is connected yet."),
    "dev": Mark("dev", "DEV", "favicon-dev.svg", "Development environment"),
    "demo": Mark("demo", "DEMO", "favicon-dev.svg", "Demonstration - fictitious data"),
    "uat": Mark("uat", "UAT", "favicon-uat.svg", "Acceptance environment (UAT)"),
    "prod": Mark("prod", "", "favicon.svg", ""),
}


def mark(kind: str, env: str) -> Mark:
    """The mark of an application of this kind running in this environment (settings.env, any case). An environment
    the kit does not know (the "test" of the tests of an application, an older copy of bnp-shared) is marked as dev:
    a screen is never taken for the production by mistake, and the mark never stops an application."""
    if kind not in KINDS:
        raise ValueError("kind: %s is expected, not %r" % (" or ".join(KINDS), kind))
    key = (env or "dev").strip().lower()
    return MARKS["proto" if kind == "proto" else key if key in ENVIRONMENTS else "dev"]

---
type: topic
id: wiki
title: The wiki
updated: '2026-12-24'
sources: [docs/adr/0001-v2-project-standard.md]
tags: [standard, knowledge]
---
# The wiki

Markdown pages with a YAML header (`type`, `id`, `title`, `updated`, `sources`), validated
against `schemas/page.schema.json`. Link with `[[page]]`. `doctor` checks headers and that the
wiki is committed. Start at [[index]].

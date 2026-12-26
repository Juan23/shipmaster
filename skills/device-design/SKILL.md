---
name: device-design
description: Official Apple (Human Interface Guidelines) and Google (Material 3, Android) design guidance, read live. Use before any front-end work - designing, building, changing or reviewing a screen, component, widget, icon or layout for iPhone, iPad, Mac, Apple Watch, Android or mobile web - and when briefing a worker for it.
---

# Device design

The device owner's live page is the source. Your memory of it is out of date: both owners change these pages several times a year. Read only the pages for the work in front of you; the Apple set alone is over 2 MB.

1. **List** each platform, component and pattern that the work touches. A dialog with a text field on iPhone and Android is four pages.
2. **Read** the owner's page for each item on the list, from the tables below. Done when every item has a page you opened in this session, or is marked "not read" with the error.
3. **Apply** the guidance. The owner's instructions and the project's design docs win over it. Prefer the system component to a custom one. Report a conflict between the project's design and a platform rule; leave the design as it is.
4. **Name** the pages you read, and each item marked "not read", in the handoff or review.

## Apple

Add `.md` to any Human Interface Guidelines address to get Markdown:

    curl -sL https://developer.apple.com/design/human-interface-guidelines/buttons.md

| Need | Page after `/design/human-interface-guidelines/` |
|---|---|
| Find a page | `components.md`, `patterns.md`, `foundations.md`, `inputs.md`, `technologies.md`. `components.md` lists groups; open the group page for its components. |
| Platform rules | `designing-for-ios.md`, `designing-for-ipados.md`, `designing-for-macos.md`, `designing-for-watchos.md`, `designing-for-iphone-duo.md` |
| Any new screen | `layout.md`, `accessibility.md`, `typography.md`, `color.md` |

A page's change log, near its end, shows what is new. All recent changes: https://developer.apple.com/design/whats-new/

## Google

| Need | Source |
|---|---|
| Android phone design | Index: https://developer.android.com/design/ui/mobile/llms.txt |
| Tablet, Wear, TV, widgets, other devices | Index: https://developer.android.com/design/ui/llms.txt |
| Material 3 in Compose code | Index: https://developer.android.com/develop/ui/compose/components/llms.txt |
| Material 3 component rules | `https://m3.material.io/components/<name>/guidelines`, also `/specs` and `/accessibility` |
| Material 3 color, type, shape, motion, layout | https://m3.material.io/styles and https://m3.material.io/foundations |

The indexes list Markdown pages that `curl` can read. m3.material.io has no Markdown and returns an empty shell to `curl`: open it in a browser. Without a browser, mark the m3 page "not read" and read Google's Markdown for the same topic:

| Topic | Page after `https://developer.android.com/develop/ui/compose/` |
|---|---|
| Component | its page in `components/llms.txt` |
| Text field | `text/user-input.md.txt` |
| List | `lists.md.txt` |
| Color, type, shape, elevation | `designsystems/material3.md.txt` |
| Layout | its page in `layouts/adaptive/llms.txt` |
| Motion, or a component with no page here | none: "not read" is the answer |

## Mobile web

Read the Apple page and the Material 3 page for the component. Take touch target size, text size, contrast, safe areas and input behaviour from them. Keep the site's own visual style.

## Briefing a worker

A worker can lack a browser or network access. Read the pages first. Put the rules that apply, in your own words, and their addresses in the brief.

## Copies

Keep addresses and short notes in your own words. Apple's pages are all rights reserved, so their text stays out of repos, memory and skills.

# OJU Video Forge — Trademarks & Brand Policy (DRAFT)

**DRAFT — NOT APPROVED — NOT EFFECTIVE**

This document defines the trademark and brand usage policy for OJU Video Forge. It reserves all rights to brand identity and does not grant any trademark license under the Apache 2.0 software license.

## 1. Reserved Trademarks

The following are trademarks or service marks of the OJU Video Forge owner and are **reserved rights**:

| Mark | Type | Registration Status |
|------|------|---------------------|
| OJU Video Forge | Word mark | Unregistered (common law) |
| OJU | Word mark | Unregistered (common law) |
| Forge Frame | Word mark | Unregistered (common law) |
| [Logo: stylized "OVF" frame] | Design mark | Unregistered (common law) |
| [Desktop app icon] | Design mark | Unregistered (common law) |

## 2. Brand Assets

**Note**: The `brand/` directory structure described below does not currently exist in the repository. Brand assets are located in `desktop/electron/assets/branding/` for the desktop application. The directory structure below is a proposed layout for future brand asset consolidation.

The following brand assets are **not** licensed under Apache 2.0 and remain proprietary:

```
brand/                    # Proposed future location (does not exist in repo)
├── logos/
│   ├── ovf-logo.svg
│   ├── ovf-logo.png
│   ├── ovf-icon.svg
│   └── ovf-icon.png
├── desktop/
│   ├── app-icon.icns
│   ├── app-icon.ico
│   ├── app-icon.png
│   └── installer-header.bmp
├── splash/
│   ├── splash-screen.png
│   └── loading-animation.gif
├── colors/
│   └── brand-palette.json
└── fonts/
    └── (if custom)
```

**Current desktop brand assets** (located in `desktop/electron/assets/branding/`):

| Asset | Path |
|-------|------|
| App icon master SVG | `desktop/electron/assets/branding/icon-master.svg` |
| App icons (PNG/ICO, multiple sizes) | `desktop/electron/assets/branding/icon-*.png`, `icon.ico` |

## 3. Permitted Uses (Community Edition)

Without explicit permission, community users **may**:

1. Use the name "OJU Video Forge" to truthfully describe the software
2. Include unmodified brand assets in unmodified distributions of the Community Edition
3. Reference the project in documentation, blog posts, presentations
4. Fork the code and distribute under Apache 2.0 with a **different** project name

## 4. Prohibited Uses

Without explicit written permission, **no one may**:

1. Use "OJU Video Forge", "OJU", "Forge Frame" or logos for a **different** product/service
2. Modify brand assets (color, proportions, composition)
3. Imply endorsement, sponsorship, or official affiliation
4. Use brand assets in commercial advertising
5. Register confusingly similar trademarks
6. Use brand assets in derivative works that compete with official distributions
7. Create "official-looking" distributions that are not from the official release channels

## 5. Fork Naming Policy

If you fork OJU Video Forge and distribute a modified version:

| Requirement | Detail |
|-------------|--------|
| Project name | Must be **different** from "OJU Video Forge" |
| Branding | Must replace all logos, app names, installer identities |
| Attribution | Must retain Apache 2.0 NOTICE with original copyright |
| Confusion | Must not imply official endorsement |

**Example**: ✅ "VideoForge Community Edition" — ❌ "OJU Video Forge Pro"

## 6. Distribution Channel Branding

| Channel | Branding |
|---------|----------|
| GitHub Releases (official) | Full OJU Video Forge branding |
| GHCR/Docker Hub (official) | Full OJU Video Forge branding |
| Community forks | Fork's own branding |
| Commercial edition | Commercial branding per agreement |

## 7. Desktop Application Branding

The Electron desktop application includes:

| Asset | Location | License |
|-------|----------|---------|
| App name ("OJU Video Forge") | `desktop/electron/package.json` (`productName`) | Reserved |
| Window title | `desktop/electron/main.js` | Reserved |
| Installer product name | `desktop/electron/package.json` (`productName`) | Reserved |
| App icon (macOS/Windows/Linux) | `desktop/electron/assets/branding/` | Reserved |
| About dialog | `desktop/electron/main.js` | Reserved |

**Community builds must replace all of the above.**

## 8. Attribution Requirements

When distributing the Community Edition (Apache 2.0):

1. Include the `NOTICE` file (generated from Apache 2.0 requirements)
2. Retain all copyright notices in source files
3. Do not remove or alter trademark notices in source code comments
4. If using brand assets in unmodified distribution, include this policy reference

## 9. Enforcement

The owner reserves the right to:
- Send cease-and-desist for unauthorized trademark use
- Request GitHub/Docker Hub to remove confusing forks
- Pursue legal remedies for trademark infringement
- Grant selective trademark licenses via written agreement

## 10. Contact

For trademark permission requests:
- **Contact method to be determined** (placeholder email `trademarks@oju-video-forge.internal` removed)
- Subject: "Trademark Permission Request — [Use Case]"

## 11. Relationship to Apache 2.0

**Apache License 2.0 Section 6 (Trademarks)** states:

> "This License does not grant permission to use the trade names, trademarks, service marks, or product names of the Licensor, except as required for reasonable and customary use in describing the origin of the Work and reproducing the content of the Work."

This policy elaborates on that provision for OJU Video Forge.

---
DRAFT — NOT APPROVED — NOT EFFECTIVE
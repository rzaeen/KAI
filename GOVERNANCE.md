# KAI Governance

KAI is an open-source community project. This document describes how decisions are made today and how the project intends to grow.

## Roles

- **Maintainers** — review and merge pull requests, cut releases, manage security reports and repository access. Founding maintainers are listed in the repository history until a formal `MAINTAINERS.md` is adopted.
- **Contributors** — anyone who opens issues, reviews, docs, translations, skills, tools, or code.
- **Community** — users and translators who report bugs and help others.

## Decision making

- Day-to-day technical decisions (small refactors, bug fixes, documentation) use **lazy consensus**: open a pull request; if no maintainer objects within a reasonable review window, it can be merged.
- Significant changes (public API changes, new runtime dependencies, new provider kinds, schema migrations, security model changes) require a short design note in `docs/` or in the pull request, review by at least one maintainer, and no unresolved objections.
- Security fixes can be merged quickly by any maintainer and disclosed responsibly.
- Arabic-first identity, open-source license (Apache-2.0), and the permission/approval safety model are **project principles** and not subject to simple majority votes; changing them requires a public RFC with broad maintainer agreement.

## Adding maintainers

Regular contributors with a sustained record of quality contributions, reviews, and respectful behaviour may be invited as maintainers by existing maintainers.

## Communication

- GitHub Issues for bugs and feature requests.
- GitHub Discussions (when enabled on the repository) for questions and RFCs.
- Private GitHub Security Advisories for vulnerabilities.

## Conflict of interest and conduct

Maintainers follow `CODE_OF_CONDUCT.md`. Anyone may raise concerns about a decision in the relevant issue or privately with another maintainer. Behaviour reports are handled according to the Code of Conduct.

## Amendments

Governance changes follow the same design-note process and are recorded in this file and `CHANGELOG.md`.

# Upstream contributions

Slop Sleuth retains the MIT license and copyright notice in [LICENSE](LICENSE).

The structured semantic-review payload and substantial-prose rule adapt concepts
and code from [Sam Havens's PR 125](https://github.com/eric-tramel/slop-guard/pull/125),
revision `fcfa7072b409bcf498b7d43e6ef71d0656db93c4`.
Slop Sleuth supplies its own audience profiles, phrase inventory, and review criteria.

The report-only `sg-hook` adapter, hook fixtures, and their tests derive from
[Eric Tramel's PR 123](https://github.com/eric-tramel/slop-guard/pull/123), revision
`b38a416ea60c0ac86936dc3cbb5493f66cf778f7`. Slop Sleuth adds explicit preset selection.

Copyright (c) 2026 Eric W. Tramel. These contributions are distributed under the
MIT license reproduced in LICENSE and included in the package distribution.

## Local reader

Copyright (c) 2026 Michelle Gill. The reader code, inline artwork and sample
draft are distributed under the MIT license in LICENSE. The public snapshot
includes the local browser reader and Marked processor. The UI draws inspiration
from [Slop Sans by Context](https://github.com/context-dot-dev/slopsans).
[EcoGPT](https://ecogpt.com) supplied DualDet-v3-9B, the teacher behind
the Slop Sans passage scorer. No third-party fonts, weights or model bundles
are included. See [integration credits](docs/integrations.md).

# Selection rules and the owner-activity test

## Which ecosystems are compared

Every ecosystem keeps its modules in one public repository, with one module per directory or file, so that a removal and a return can both be read from the git history.

- **Prebid.js and Prebid Server** are the case under study. The Go version of Prebid Server stands for both versions, because most of their removals are the same decisions.
- **OpenTelemetry Collector contrib and Telegraf** were chosen for opposite removal policies. OpenTelemetry removes unmaintained components within months. Telegraf keeps deprecated plugins for years.
- **Home Assistant** was added because removed integrations were seen to come back there.
- **Vendor-integration repositories** had to meet four criteria, judged from documentation and directory layout:
  1. Modules are specific to a vendor, and the vendor gains business from being present.
  2. The project removes modules under a rule a vendor can meet, such as an interface change, a quality or test bar, or a maintainer requirement.
  3. The tree holds 100 or more modules and five or more years of history.
  4. The project is outside advertising.

  Nine candidates were considered, and all nine are counted and reported: ActiveMerchant, Airbyte, Auth.js, LangChain, LlamaIndex, n8n, RudderStack, Segment and Superset. Superset and LangChain have fewer than 100 modules. RudderStack, LangChain and LlamaIndex have less than five years of history. These four are supplementary cases.
- **Firmware boards** (coreboot and U-Boot) were chosen because removal follows an announced deadline that a board's maintainer can meet, and the tree is where board support is shared. They are reported as a group of their own.
- **Apache Camel** was chosen because its components connect to outside services and dozens of them are removed in the run-up to a major release.

A five-year estimate is given only where at least 20 modules are observed that long.

## The owner-activity test

The test asks whether modules that were still being worked on when they were removed return more often than the rest.

- **Unit:** every removal in the first-parent history of each of the 17 ecosystems, before curation. U-Boot boards are counted by board directory.
- **Targeted commit:** a commit that touches at most three modules of the ecosystem and is not the commit that removes the module.
- **Active at removal:** at least one targeted commit touched the module in the 365 days before the removal. Only commits dated before the removal date count.
- **Returned:** the module is present again at any later date.
- **Variants:** same-day returns left out, windows of 180 and 730 days, and targeted commits that touch one module only.

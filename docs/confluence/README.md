# OpenSRE operational documentation

Copy each numbered document into a separate Confluence page. Use the integration guide, EC2 setup and user guide as the three operational pages. The Jira pack contains individual copy-ready tickets for reconstructed delivery work and future deployment work.

| Document | Intended use |
| --- | --- |
| 01-integrations.md | Integration capabilities, required inputs, connection commands and scope |
| 02-ec2-setup.md | RHEL 9 installation, approved dependency route, validation and troubleshooting |
| 03-user-guide.md | Onboarding, models, shell commands, investigations, reports, memory and automation |
| 04-jira-tickets.md | Individual ticket drafts with acceptance criteria and evidence requirements |

The EC2 checklist includes the deployment preflight from opensre-custom at cbcdef3ec4f184871ac742752eb6980ce1ddcee7. The other pages were prepared against 78fd6499c095f8190beea449ea6b846330805a3a. Office deployment uses a copied snapshot under sigma-sre-utilities/opensre on feat/opensre. The exact office deployment revision was not available during writing.

The operator reported successful pod RCA on EC2. No independent certification of all integrations, production accuracy or persistent background service is implied. Confluence pages and Jira issues have not been published to external services.

Preserve original project licensing and attribution. Configuration examples contain placeholders and synthetic queries. Replace them with approved deployment values.

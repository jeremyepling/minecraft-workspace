# Keep campaign facts separate from player progress

A Riverside quest must retain its FTB identity when the web guide changes. A second pack must be able to compile a book without the website. Use a versioned static document for the guide and for the local tools Brine calls.

Riverside owns campaign choices, resource names, survey data and extensions. Modpack Toolkit owns campaign v1, validation, FTB serialization and pure queries over the document and a supplied snapshot. Quest Atlas owns presentation, project storage and conversation focus. Brine reads current inventory and submits game requests. Only FTB confirms completion and rewards. A checklist, project selection or planned shipment cannot provide that confirmation.

Run author checks in Modpack Toolkit before emitting a book, including builds without the guide. The pack supplies its own rules, recipe bindings, server capture and freshness policy. Toolkit checks the supplied data and can suggest matching recipe IDs without changing the campaign. Quest Atlas displays preparation and progress. Its standalone renderer carries the Toolkit preparation resolver for existing documents. A missing recipe capture cannot establish compatibility.

Keep the pack's two Git pins together. Verify the compiler on its own, the guide on Orchard Railway, and the [combined pack](../workbench-pilot.md#pack-development) against both pins. The pinned campaign test uses the generated Riverside data with temporary local state. Run Brine's offline conversation replay separately when changing its input. Older pinned exports keep their original checks.

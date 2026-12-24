# Dataset manifest and governance

Acquired 2026-12-22 for local research. See scripts/fire/acquire.py for exact
URLs and docs/FIRE_TEST_MEASUREMENTS.json for byte counts and SHA-256 digests.
No random sampling or random seed. Original archives, identifying information,
annotations, source quotes, inferred predicates and databases stay under ignored
work/fire. Do not publish, reidentify, profile people or infer misconduct.
Source timestamps remain metadata. The experiment timestamp used for envelopes
is a fixed observation convention, never an inferred historical event date.

## Slack

[Zenodo 3763432](https://zenodo.org/records/3763432), DOI 10.5281/zenodo.3763432,
Chatterjee et al., version 2.0.0. Zenodo metadata says other-open. No specific
permissive redistribution license was identified. The authors describe research
permissions in their [repository](https://github.com/preethac/Software-related-Slack-Chats-with-Disentangled-Conversations).
The Zenodo ZIP returned HTTP 504. Used the authors' GitHub 2.0.0 tag ZIP.
Its packaging differs from the Zenodo ZIP. No claim of byte equivalence.
Parse 2017 merged-pythondev-help.xml as XML, first 600 nonempty messages,
retaining timestamp, user and conversation ID. Use first 400 Unicode characters
of decoded text. Early messages overrepresent a few conversations.

## Enron

[CMU May 7 2015 archive](https://www.cs.cmu.edu/~enron/), FERC release cleaned
by CALO. CMU offers research access and requests privacy sensitivity. No general
redistribution grant assumed. No attachments. Read tar members in order,
regular files at most 200000 bytes, first 600 unique nonblank string bodies
using Python email parsing, no extraction to arbitrary paths. Preserve archive
path, subject, date and body. First 400 characters include whitespace and
sometimes signatures or forwarded material. A partial streaming download
provided the initial window. Complete archive yielded identical sample hashes.
This is a mailbox prefix, not a population survey. Do not export the local view.

## Spain

[SNPSAP/BDNS](https://www.infosubvenciones.es/bdnstrans/GE/es/avisolegal)
concesiones/busqueda, page 0 sizes 200 and 10000. Dynamic, potentially corrected
data. Reuse subject to official notice, attribution, integrity and privacy.
No reverse identification. Live responses may drift. Scripts refuse silent
substitution. Source for every monetary field is BDNS as retrieved above.
Use id as grain, fechaConcesion as validity start, importe as awarded EUR.
Only the same grant instrument is summed. Exclude loans and other instruments.
Do not add ayudaEquivalente. No claim of payment, contract value, budget or
absence of economic overlap beyond the distinct-record assumption. Map
award → nivel3 department scoped to nivel2 → nivel2 administration. Group labels
include local authorities. The internal region field is administrative.
Read-only evidence projections omit individual recipients. Preserve the UPM
institution alone for the identity probe. All other recipient memberships
remain unknown. Source rows can be located by ID in the retained JSON.

[AEBOE open data](https://www.boe.es/datosabiertos/api/api.php), BOE and BORME
summaries dated 2025-01-08. Cite source and date, preserve meaning and do not
imply sponsorship. BOE-A-2025-389 identifies a cooperation agreement with
Universidad Politécnica de Madrid. Its [electronic seal](https://sede.upm.es/acreditacion-identidad)
independently binds Q2818015F to that institution. AI-assisted review approved
one scoped experimental match across the two source identities. The agreement
is not linked to any grant as its purpose or cause. Mapping edges are valid
at the observation snapshot. BORME was inspected only. PLACSP and IGAE were
not required once compatible sources were found. No alternative payment
or procurement data were blended into the measure.

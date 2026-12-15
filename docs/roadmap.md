# Roadmap

These are possible directions. No delivery dates or integrations are promised.

## Near term

- Expand interruption tests across supported Python versions and filesystems.
- Evaluate a read-only inspection tool for incomplete checkpoints and a versioned migration policy.
- Design optional retry policies with explicit limits, human review and idempotency requirements.

## Applications to explore

The [current examples](examples.md) already demonstrate local least-squares fitting, context preparation and parallel engineering checks. The following integrations remain future work.

| Area | Possible use of the runner | Work still needed |
| --- | --- | --- |
| AI engineering | Order evaluation fixtures and report checks | Trusted evaluation handlers and reproducible input hashes |
| Machine learning pipelines | Coordinate preparation, training and evaluation stages | Artifact manifests, isolation and resource controls |
| Generative AI | Track generation and review steps | Data policies, model adapters and output validation |
| Agent orchestration | Gate handoffs on explicit prerequisites | Identity, permission checks and approval records |
| MLOps | Resume interrupted local validation jobs | Provenance, promotion controls and deployment integration |

The current package provides scheduling and checkpoints. It has no model runtime, provider gateway, agent service or deployment client.

# Tending the necropolis

Pick an [open issue](https://github.com/drawmeanelephant/rotkeeper-blood/issues) and keep changes small enough to verify independently. Start with the [build instructions](README.md) and [reference revisions](ARCHITECTURE.md).

Implement runtime behavior in Blood. Keep the Bash and Blood checkouts read-only. Test the original dispatcher in disposable exports only. Never commit generated sites, local toolchains, private author material or credentials.

Run `make test`, `make check` and `make integration`. For renderer changes, also run `make differential` with the pinned reference tools installed. Explain any new output differences in [COMPATIBILITY.md](COMPATIBILITY.md). Preserve the assertions that already pass.

Open a pull request against main. Link the issue, describe the observed behavior, and include verification results and remaining gaps.

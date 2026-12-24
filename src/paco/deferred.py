"""Summary execution defers proof construction; never claims a serialized proof."""

from paco.provenance import Provenance


class DeferredProvenance(Provenance):
    def token(self, name):
        return self.true

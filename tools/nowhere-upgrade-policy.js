const { nowhereCapabilities } = require('./nowhere-capabilities');
function requiresPreludeConfirmation(instance, targetVersion) {
  return Boolean(instance.role !== 'egress' && Number(instance.morph) === 1 && Number(instance.tcpPort) > 0
    && nowhereCapabilities(targetVersion).requiresAuthenticatedPrelude
    && !nowhereCapabilities(instance.version).requiresAuthenticatedPrelude);
}
function requiresUdpConfirmation(instance, targetVersion) {
  return Boolean(nowhereCapabilities(instance.version).udpSocketExtension)
    !== Boolean(nowhereCapabilities(targetVersion).udpSocketExtension);
}
module.exports = { requiresPreludeConfirmation, requiresUdpConfirmation };

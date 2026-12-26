// Offline host preflight. Never boot, mount, start a listener or fetch media.
import Foundation
import Virtualization

@main struct Probe {
    @MainActor static func main() async {
        guard VZVirtualMachine.isSupported else {
            print("BLOCKED: Virtualization framework unavailable")
            exit(1)
        }
        let config = VZVirtualMachineConfiguration()
        config.bootLoader = VZMacOSBootLoader()
        config.cpuCount = 2
        config.memorySize = 4 << 30
        config.socketDevices = [VZVirtioSocketDeviceConfiguration()]
        guard config.networkDevices.isEmpty, config.directorySharingDevices.isEmpty,
              config.serialPorts.isEmpty, config.consoleDevices.isEmpty,
              config.storageDevices.isEmpty, config.socketDevices.count == 1 else {
            print("BLOCKED: unexpected device defaults")
            exit(1)
        }
        print("VZ supported; candidate: 2 CPUs, 4 GiB, NICs=0 shares=0 consoles=0 disks=0 Virtio sockets=1")
        do {
            try config.validate()
            print("BLOCKED: incomplete Mac configuration accepted")
            exit(1)
        } catch {
            print("Missing Mac platform rejected: \((error as NSError).code)")
        }
        guard CommandLine.arguments.count == 2 else {
            print("BLOCKED: supply one independently verified local macOS restore IPSW")
            exit(2)
        }
        let url = URL(fileURLWithPath: CommandLine.arguments[1])
        do {
            let fields = try url.resourceValues(forKeys: [.isRegularFileKey, .isSymbolicLinkKey, .volumeIsLocalKey])
            guard fields.isRegularFile == true, fields.isSymbolicLink == false, fields.volumeIsLocal == true else {
                print("BLOCKED: require a regular local file")
                exit(1)
            }
            let image = try await VZMacOSRestoreImage.image(from: url)
            guard image.isSupported, let requirements = image.mostFeaturefulSupportedConfiguration,
                  requirements.hardwareModel.isSupported,
                  requirements.minimumSupportedCPUCount <= config.cpuCount,
                  requirements.minimumSupportedMemorySize <= config.memorySize else {
                print("BLOCKED: incompatible media or resource requirements")
                exit(1)
            }
            let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
            try FileManager.default.createDirectory(at: temp, withIntermediateDirectories: false,
                                                    attributes: [.posixPermissions: 0o700])
            do {
                try validate(config, requirements.hardwareModel, temp)
            } catch {
                try FileManager.default.removeItem(at: temp)
                throw error
            }
            try FileManager.default.removeItem(at: temp)
            print("Configuration validated for macOS build \(image.buildVersion); no boot or transport proof")
        } catch {
            print("BLOCKED: media or configuration error \((error as NSError).code)")
            exit(1)
        }
    }

    static func validate(_ config: VZVirtualMachineConfiguration, _ hardware: VZMacHardwareModel,
                         _ temp: URL) throws {
        let platform = VZMacPlatformConfiguration()
        platform.hardwareModel = hardware
        platform.machineIdentifier = VZMacMachineIdentifier()
        platform.auxiliaryStorage = try VZMacAuxiliaryStorage(creatingStorageAt: temp.appendingPathComponent("aux"),
                                                             hardwareModel: hardware, options: [])
        config.platform = platform
        let url = temp.appendingPathComponent("empty")
        try Data().write(to: url, options: .withoutOverwriting)
        let handle = try FileHandle(forWritingTo: url)
        try handle.truncate(atOffset: 64 << 30)
        try handle.close()
        let disk = try VZDiskImageStorageDeviceAttachment(url: url, readOnly: false)
        config.storageDevices = [VZVirtioBlockDeviceConfiguration(attachment: disk)]
        let graphics = VZMacGraphicsDeviceConfiguration()
        graphics.displays = [VZMacGraphicsDisplayConfiguration(widthInPixels: 1280, heightInPixels: 800,
                                                               pixelsPerInch: 80)]
        config.graphicsDevices = [graphics]
        try config.validate()
    }
}

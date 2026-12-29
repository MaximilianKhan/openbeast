// Compile on the controller Mac. No password, biometric data or key crosses IPC.
import Foundation
import LocalAuthentication

guard CommandLine.arguments.count == 2 else { exit(2) }
let context = LAContext()
let reason = CommandLine.arguments[1]
guard context.canEvaluatePolicy(.deviceOwnerAuthentication, error: nil) else { exit(1) }
context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason) { ok, _ in
    exit(ok ? 0 : 1)
}
RunLoop.main.run()

"""Offline checks for the shared mobile request contract, with no live network or keychain."""
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory
import re

BASE = Path(__file__).resolve().parents[1]
CLIENTS = [
    (BASE / "TravelDiaryClient", "https://diary.dreamwhale.top", "cn.zhaodk.TravelDiary"),
    (BASE.parent.parent / "Reference/LookHealthClient/SparkClient/SparkClient",
     "https://api.dreamwhale.top", "cn.Zhaodk.Health"),
]

CHECK = '''
let production = "__ORIGIN__"
let debug = "https://diary-dev.dreamwhale.top"
#if DEBUG
let expected = debug
#else
let expected = production
#endif
precondition(AppEnvironment.current.apiBaseURL.absoluteString == expected)
for url in [production, debug, expected + ":443", expected + ":8443",
            expected + ".example.org", "https://oss.example", "http://127.0.0.1:20000",
            expected.replacingOccurrences(of: "https://", with: "http://"),
            expected.replacingOccurrences(of: "https://", with: "https://user:password@")] {
    var request = URLRequest(url: URL(string: url + "/api/v1/auth/token/refresh/")!)
    request.setValue("spoofed", forHTTPHeaderField: "X-Bundle-ID")
    SparkAPIContext.apply(to: &request, bundleID: "__BUNDLE__")
    precondition(request.value(forHTTPHeaderField: "X-Bundle-ID") == ([expected, expected + ":443"].contains(url) ? "__BUNDLE__" : nil))
}
precondition(!SparkAPIContext.accepts(URL(string: expected + "/upload")!))
for (input, expected) in [("development","sandbox"), ("production","production"), ("unknown","")] {
    let plist = try PropertyListSerialization.data(
        fromPropertyList: ["Entitlements":["aps-environment":input]], format: .xml, options: 0)
    let profile = Data([0,1,2]) + plist + Data([0,1,2])
    precondition((SparkAPIContext.pushEnvironment(in: profile) ?? "") == expected)
}
precondition(SparkAPIContext.pushEnvironment(in: Data()) == nil)
'''

def check(root, origin, bundle):
    net = root / "Projects/Core/Networking"
    transport = next(net.glob("*NetworkTransport.swift")).read_text()
    engine = next(net.glob("*NetworkEngine.swift")).read_text()
    for source in [engine, (net / "AuthTokenProvider.swift").read_text()]:
        assert "SparkAPIContext.apply(to: &urlRequest)" in source
        assert "requireSession(" in source
    repository = (root / "Projects/Features/AccountManagement/Infrastructure/DefaultAccountManagementRepository.swift").read_text()
    assert repository.count('scene: "account_deactivation"') == 2
    assert "SparkKeychain.loadDeviceSecret()" in repository
    routes = set(re.findall(r'path: "(/api/v1/[^"]+/)"', '\n'.join(
        p.read_text() for p in (net / "API").rglob("*.swift")
    )))
    required = ["auth/password/login", "auth/device/login", "auth/apple/login", "auth/session",
                "auth/logout", "otp/email/request", "otp/email/verify", "otp/phone/request",
                "otp/phone/verify", "deactivation", "accounts/identities"]
    assert {"/api/v1/" + path + "/" for path in required} <= routes
    with TemporaryDirectory() as tmp:
        script = Path(tmp) / "main.swift"
        environment = next((root / "Projects/App/Sources/App").glob("*AppEnvironment.swift")).read_text()
        # Compile the actual environment selector and API URL without UI or OCR dependencies.
        environment = environment[:environment.index("\n    }", environment.index("var apiBaseURL:"))] + "\n    }\n}\n"
        script.write_text(environment + transport[transport.index("nonisolated enum SparkAPIContext"):]
                          + CHECK.replace("__ORIGIN__", origin).replace("__BUNDLE__", bundle))
        for flags in [[], ["-D", "DEBUG"], ["-D", "STAGING"]]:
            binary = Path(tmp) / "check"
            run(["swiftc", *flags, str(script), "-o", str(binary)], check=True)
            run([str(binary)], check=True)
    print("PASS", bundle)

def check_upload_prefix(root):
    """Decode the server contract and exercise the same OSS key builder as iOS."""
    core = root / "Projects/Core"
    codable = (root / "Projects/Foundation/Extensions/Codable+Extensions.swift").read_text()
    travel = root == CLIENTS[0][0]
    if travel:
        api = (root / "Core/Networking/SupportAPIs.swift").read_text()
        dto = api[api.index("struct OCRSTSCredentialsResponse"):api.index("struct SupportOSSAPI")]
    else:
        dto = (core / "Networking/API/OCR/OCRAPI.swift").read_text().split("struct SparkOCRAPI")[0]
    source = codable.split("// MARK:")[0] + dto

    source += (core / "OSS/AliyunOSSRuntimeConfig.swift").read_text()
    source += (core / "OSS/FileUtilities.swift").read_text()
    source += r'''
let decoder = JSONDecoder()
decoder.keyDecodingStrategy = .convertFromSnakeCase
for prefix in ["SparkClient/users/123/", "SparkClient/users/123", "", "../bad", "missing"] {
    var credentials = ["access_key_id":"x","access_key_secret":"y","bucket_name":"b",
                       "endpoint":"test.invalid","region":"local"]
    if prefix != "missing" { credentials["object_prefix"] = prefix }
    let data = try JSONSerialization.data(withJSONObject: credentials)
    let response = try decoder.decode(OCRSTSCredentialsResponse.self, from: data)
    let cfg = AliyunOSSRuntimeConfig(response: response)
    if prefix == "" || prefix == "../bad" {
        precondition(cfg == nil)
    } else {
        let key = FileUtilities.makeObjectKey(prefix: cfg!.objectPrefix + "/20261220",
                                              uuidString: "example", filename: "actual.pdf")
        let expected = prefix == "missing" ? "SparkClient/" : "SparkClient/users/123/"
        precondition(key == expected + "20261220/example/actual.pdf")
    }
}
'''
    if travel:
        source = source.replace("decoder.decode(OCRSTSCredentialsResponse.self", "decoder.decode(OSSCredentialsResponse.self")
        source = source.replace("SparkClient/users/123", "traveldiary/attachments/users/123").replace('"SparkClient/"', '"TravelDiaryClient/"')
    with TemporaryDirectory() as tmp:
        source_file = Path(tmp) / "main.swift"
        source_file.write_text(source)
        run(["swift", str(source_file)], check=True)
    print("PASS STS upload prefixes", root.name)


if __name__ == "__main__":
    for client in CLIENTS:
        check(*client)
        check_upload_prefix(client[0])

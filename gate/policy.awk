# Input is the kernel's ip -o link and address output, never request data.
# One IPv4 address per named bridge. No fallback by attachment order.
function canonical(id, parts) {
    return id ~ /^[0-9a-f-]+$/ && split(id, parts, "-") == 5 &&
        length(parts[1]) == 8 && length(parts[2]) == 4 &&
        length(parts[3]) == 4 && length(parts[4]) == 4 && length(parts[5]) == 12
}
function cidr(base, prefix) {
    return sprintf("%d.%d.%d.%d/%d", int(base/16777216), int(base/65536)%256,
                   int(base/256)%256, base%256, prefix)
}
{
    name = $2
    sub(/(@.*|:)$/, "", name)
    if (name == "lo") next
    if (name != "invest0" && name != "foundry0") bad = 1
    if ($2 ~ /:$/) {
        links[name]++
        next
    }
    if ($3 != "inet" || ++count[name] != 1 ||
        split($4, a, /[.\/]/) != 5 || a[5] < 8 || a[5] > 30 ||
        a[1] == 127 || a[1] == 0 || a[1] >= 224) {
        bad = 1
        next
    }
    ip = ((a[1]*256 + a[2])*256 + a[3])*256 + a[4]
    size = 2 ^ (32 - a[5])
    first[name] = int(ip / size) * size
    last[name] = first[name] + size - 1
    network[name] = cidr(first[name], a[5])
}
END {
    if (bad || links["invest0"] != 1 || links["foundry0"] != 1 ||
        count["invest0"] != 1 || count["foundry0"] != 1 ||
        (first["invest0"] <= last["foundry0"] && first["foundry0"] <= last["invest0"])) exit 1

    # Spec 030 (#551): no list (unset, empty or "*") admits every canonical
    # repository ID, and then every evidence read is forwarded to the routes
    # that require a per-run pass. A list restricts, and forwards as before.
    policy = ENVIRON["GATE_PERMITTED_REPO_IDS"]
    unrestricted = (policy == "" || policy == "*")
    n = unrestricted ? 0 : split(policy, ids, ",")
    if (n > 100 || (!unrestricted && policy ~ /(^,|,,|,$)/)) exit 1
    for (i = 1; i <= n; i++) {
        if (!canonical(ids[i]) || seen[ids[i]]++) exit 1
    }
    print network["invest0"], "investigation;" > "peers.inc"
    print network["foundry0"], "foundry;" > "peers.inc"
    # Both files are truncated on every start, whatever the mode was before.
    print "# Validated repository keys" > "repositories.inc"
    for (i = 1; i <= n; i++) print ids[i], "1;" > "repositories.inc"
    print "# Evidence forwarding" > "forward.inc"
    if (unrestricted) {
        h = "[0-9a-f]"
        four = h h h h
        print "\"~^" four four "-" four "-" four "-" four "-" four four four "$\" 1;" > "repositories.inc"
        print "\"~^evidence\\.\" \"/v1/investigation-evidence$gate_suffix\";" > "forward.inc"
    }
}

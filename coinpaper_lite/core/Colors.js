.pragma library

function mix(a,b,f) {
    const x=Qt.color(a),y=Qt.color(b)
    return Qt.rgba(x.r+(y.r-x.r)*f,x.g+(y.g-x.g)*f,x.b+(y.b-x.b)*f,1)
}

function marker(change) {
    if (change>0) return {glow:"#00dc69", line:"#00b961", core:"#66ffab", light:"#e1fff0", text:"#7affbf"}
    if (change<0) return {glow:"#ff203d", line:"#ee2040", core:"#ff5360", light:"#fff0eb", text:"#ff9699"}
    return {glow:"#dbe4ed", line:"#91a6b0", core:"#edf7fc", light:"#ffffff", text:"#f2f7fa"}
}
function beacon(oldChange,change,progress) {
    const target=marker(change)
    if (progress>=1 || Math.sign(oldChange)===Math.sign(change)) return target
    const from=marker(oldChange)
    for (const key of Object.keys(target)) target[key]=mix(from[key],target[key],progress)
    return target
}

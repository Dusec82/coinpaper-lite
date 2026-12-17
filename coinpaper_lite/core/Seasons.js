.pragma library
.import "Sky.js" as Sky
.import "Colors.js" as Colors

// Sample once per solar day at the selected longitude. A fixed phase origin
// avoids jumps at New Year, including in the southern hemisphere.
function localDay(now,city) {
    return city ? Math.floor(now/86400000+city.lon/360) : 0
}

function season(day,city) {
    if (!city) return null
    const code=city.climate || ""
    const lat=Math.abs(city.lat)
    const phase=2*Math.PI*(day-19)/365.2425 + (city.lat<0 ? Math.PI : 0)
    const cold=Math.cos(phase)
    const warming=Math.sin(phase)
    const polar=code[0]==="E"
    const continental=code[0]==="D"
    const tropical=code[0]==="A"
    const arid=code[0]==="B"
    const hotDry=arid && code[2]==="h"
    const shortSummer=polar || (continental && (code[2]==="c" || code[2]==="d"))
    const range=tropical || hotDry ? .08 : Sky.smooth(12,48,lat)
    const frost=code==="EF" ? 1 : shortSummer ? Sky.smooth(-.86,.24,cold)
        : continental ? Sky.smooth(.04,.77,cold)
        : arid ? (hotDry ? 0 : .46*Sky.smooth(.38,.91,cold))
        : code ? (code==="Cfc" ? .55 : .13)*range*Sky.smooth(.63,1,cold)
        : Sky.smooth(40,65,lat)*Sky.smooth(.05,.82,cold)
    const dry=arid ? (code[1]==="W" ? .95 : .56)
        : code.startsWith("Cs") ? .63*Sky.smooth(.05,1,-cold) : 0
    const autumn=polar ? 0 : range*Sky.smooth(.32,.97,-warming)*(1-frost)*(1-dry)
    const grass=(polar ? .14 : 1)*(1-dry)*(1-frost)*(1-autumn)
        *(1-range*Sky.smooth(-.35,.8,cold)*.87)
    return {frost,grass,autumn,dry,spring:range*Math.max(0,warming)}
}

function tint(colors,s,clock) {
    if (!s) return colors
    const light=.08+.92*clock.light
    const ice=.08+.92*clock.light+.26*(clock.moonlight || 0)
    const meadow=Colors.mix("#498667","#89ad60",s.spring)
    for (const i of [5,6]) {
        const strength=light*(i===5 ? .52 : .66)
        let base=Colors.mix(colors[i],meadow,s.grass*strength)
        base=Colors.mix(base,"#b36731",s.autumn*strength)
        base=Colors.mix(base,"#c19762",s.dry*strength)
        colors[i]=Colors.mix(base,"#98b7cf",s.frost*ice*.35)
    }
    colors[3]=Colors.mix(colors[3],"#c6def2",s.frost*ice*.48)
    colors[3]=Colors.mix(colors[3],"#dfab71",s.autumn*light*.4)
    colors[2]=Colors.mix(colors[2],"#d4e5f7",s.frost*light*.37)
    return colors
}

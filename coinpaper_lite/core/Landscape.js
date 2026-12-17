.pragma library
.import "Seasons.js" as Seasons
.import "Sky.js" as Sky
.import "Colors.js" as Colors

// Sky, upper air, horizon, valley, sunlight, distant slopes, ridge, ink.
const skies = [
    [-7, "#080e20","#263146","#71687b","#5b5268","#eebca7","#343950","#222738","#080d19"],
    [-3, "#180f26","#482034","#e26950","#85415a","#ffbd88","#7a3749","#3c2036","#100d20"],
    [0, "#0b172a","#263854","#a6acb4","#697f98","#f2deba","#526a82","#273856","#0a1121"],
    [.8,"#09142b","#243659","#fdb775","#a08087","#ffda91","#656185","#263452","#070e20"],
    [4, "#061d2a","#174257","#ffd587","#628c83","#ffdc90","#397274","#163c4a","#061823"]
]
function palette(change) {
    let i=1
    while (i<skies.length-1 && skies[i][0]<change) i++
    const a=skies[i-1], b=skies[i]
    const f=Math.max(0,Math.min(1,(change-a[0])/(b[0]-a[0])))
    return a.slice(1).map((x,j)=>Colors.mix(x,b[j+1],f))
}
function hash(n) {
    const x=Math.sin(n*17.78+42.14)*42564.825
    return x-Math.floor(x)
}
function noise(x) {
    const i=Math.floor(x)
    return hash(i)*(i+1-x)+hash(i+1)*(x-i)
}
function ridge(x,seed) {
    let y=0
    for (let k=0;k<8;k++) {
        y+=(noise(seed+x)-.5)*Math.pow(.55,k)
        x*=2.12
    }
    return y
}
function band(c,w,h,fn,style) {
    c.beginPath()
    c.moveTo(0,h)
    for (let x=0;x<w;x+=2) c.lineTo(x,fn(x))
    c.lineTo(w,fn(w))
    c.lineTo(w,h)
    c.closePath()
    c.fillStyle=style
    c.fill()
}
function pine(c,x,y,h,n,snowOnly=false) {
    if (!snowOnly) c.moveTo(x,y-h)
    // Distant pines are a few pixels wide. Use a single silhouette there.
    if (h < 48) {
        c.lineTo(x-h*.095,y)
        c.lineTo(x+h*.095,y)
        c.closePath()
        return
    }
    const detail=21
    for (const sign of [-1,1]) {
        for (let k=0;k<detail;k++) {
            const j=sign<0 ? k : detail-1-k
            const f=(j+1)/detail
            const dx=h*(.007+.103*f)*sign*(.52+.65*hash(n+j*sign))
            const level=y-h*(1-.91*f)
            const rise=h*(.016+.056*f)
            if (snowOnly) {
                // Short tapered caps along the exposed edge of each bough.
                // Keep the gaps fixed as the light and snow cover change.
                const deposit=hash(97*n+31*j+sign)
                if (deposit<.35 || j<2 || j>17) continue
                const top=level-rise
                const depth=h*.009*deposit
                c.moveTo(x+dx*.32,top+rise*.04)
                c.lineTo(x+dx*.67,top+rise*.31-depth)
                c.lineTo(x+dx*.94,top+rise*.54)
                c.lineTo(x+dx*.61,top+rise*.34+depth*.75)
                c.closePath()
                continue
            }
            if (sign<0) c.lineTo(x+dx*.27,level-rise)
            c.lineTo(x+dx,level)
            c.lineTo(x+dx*.79,level-rise*.32)
            c.lineTo(x+dx*.91,level-rise*.48)
            if (sign>0) c.lineTo(x+dx*.27,level-rise)
        }
        if (!snowOnly && sign<0) {
            c.lineTo(x-h*.009,y-h*.13)
            c.lineTo(x-h*.009,y+.045*h)
            c.lineTo(x+h*.009,y+.045*h)
            c.lineTo(x+h*.009,y-h*.13)
        }
    }
    if (!snowOnly) c.closePath()
}
// Keep the expensive terrain samples for the lifetime of one screen size.
function terrain(w,h,u,sx,depth) {
    const distant=[], forest=[], snowline=[]
    for (let x=0;x<w;x+=Math.max(3,Math.floor(u/160))) {
        const t=x/u
        snowline.push([x,h*(.086*(noise(15*t)-.5)+.043*(noise(57*t)-.5)+.019*hash(x))])
    }
    for (let j=0;j<3;j++) {
        const samples=[]
        for (let x=0;x<w;x+=2)
            samples.push(h*(.455+.057*j+.186*ridge(4*x/w+2,74+j*16)))
        distant.push(samples)
    }
    for (let j=0;j<4;j++) {
        const samples=[]
        for (let x=0;x<w;x+=2) {
            // Reserve clearance for the entire range of the moving beacon.
            samples.push(Math.max(depth+u*.067-Math.abs(x-sx)*.41,
                h*(.766+.068*j+.088*ridge(x/w*3+12,49+j*8)
                +.087*Math.sin(4.5*x/w+1.3*j)-.035*Math.abs(x/w-.5))))
        }
        forest.push(samples)
    }
    return {distant,forest,snowline}
}
function lighting(clock,change,season) {
    const colors=Seasons.tint(Sky.palette(clock,palette(change),change),season,clock)
    const snow=season ? season.frost : 0
    const silver=Colors.mix("#3c5774","#acc9e7",clock.moonlight || 0)
    const powder=Colors.mix(silver,Colors.mix("#ffddbc","#eef7ff",clock.day),clock.light)
    return {clock,colors,season,snow,powder}
}
function background(c,v,terrain,light,sy) {
    const w=v.width,h=v.height,u=v.u,sx=w-v.edge
    const {clock,colors}=light
    const [,,haze,fog,,far]=colors
    Sky.draw(c,w,h,u,clock,colors)
    // Distant ridges fall away around the endpoint.
    for (let j=0;j<3;j++) {
        const tint=Colors.mix(haze,far,.33+.1*clock.day+j*.23)
        const g=c.createLinearGradient(0,h*.36,0,h*.79)
        g.addColorStop(0,tint)
        g.addColorStop(1,Colors.mix(fog,far,.4*clock.day))
        band(c,w,h,x=>{
            const valley=Math.exp(-Math.pow((x-sx)/(.2*w),2))
            return terrain.distant[j][x/2]+valley*(sy-h*(.31+.165*clock.day))
        },g)
    }
}
function market(c,v,pts,light,terrain) {
    const {clock,colors}=light
    const [,,,fog,sun,far,rock,ink]=colors
    const w=v.width,h=v.height,u=v.u
    const end=pts[pts.length-1],sx=end.x,sy=end.y
    // Paint a faceted near face whose upper contour is the price path.
    const slope=c.createLinearGradient(0,v.plotTop,0,h*.866)
    slope.addColorStop(0,Colors.mix(rock,far,.38))
    slope.addColorStop(.48,rock)
    slope.addColorStop(1,Colors.mix(far,fog,.74))
    c.save()
    c.beginPath()
    c.moveTo(0,pts[0].y+u*.026)
    for (const p of pts) c.lineTo(p.x,p.y)
    c.lineTo(w,sy+u*.08)
    c.lineTo(w,h)
    c.lineTo(0,h)
    c.closePath()
    c.fillStyle=slope
    c.fill()
    // The ridge has a transparent canvas of its own. Its alpha can mask
    // the facets directly without a complex clip path on every polygon.
    c.globalCompositeOperation="source-atop"
    if (light.snow>.001) {
        // A broken snowline covers high ground first. The alpha mask keeps
        // the snow below the moving price contour even during interpolation.
        const level=h*(.34+.31*light.snow)
        const snow=c.createLinearGradient(0,h*.32,0,level+h*.044)
        snow.addColorStop(0,Qt.alpha(light.powder,.91*Sky.smooth(0,.35,light.snow)))
        snow.addColorStop(.79,Qt.alpha(light.powder,.53*light.snow))
        snow.addColorStop(1,Qt.alpha(light.powder,0))
        c.beginPath()
        c.moveTo(0,0)
        for (const point of terrain.snowline) c.lineTo(point[0],level+point[1])
        c.lineTo(w,level)
        c.lineTo(w,0)
        c.closePath()
        c.fillStyle=snow
        c.fill()
    }
    const face=Colors.mix("#96bce2","#f7eacd",clock.day)
    for (let i=1;i<pts.length;i++) {
        const a=pts[i-1],b=pts[i],lit=b.y>a.y
        c.beginPath()
        c.moveTo(a.x,a.y)
        c.lineTo(b.x,b.y)
        for(let k=1;k<=5;k++) c.lineTo(b.x+u*(k*.017+hash(i+k)*.026),b.y+u*k*.038)
        c.lineTo(a.x+u*.019,a.y+u*.056)
        c.closePath()
        c.fillStyle=lit ? Qt.alpha(face,(.024+hash(i)*.059)*(1+clock.day*.74+(clock.moonlight || 0)*.62)) : Qt.alpha(ink,.07+hash(i)*.25)
        c.fill()
    }
    c.restore()
    const rim=c.createLinearGradient(0,0,w,0)
    rim.addColorStop(0,Qt.alpha("#e6f4f4",.56))
    rim.addColorStop(1,Qt.alpha("#e6f4f4",.82))
    c.strokeStyle=rim; c.lineWidth=Math.max(1.1,u*.0017)
    c.lineJoin="round"
    c.beginPath()
    c.moveTo(pts[0].x,pts[0].y)
    for(const p of pts) c.lineTo(p.x,p.y)
    c.stroke()
    const summit=pts.reduce((a,b)=>a.y<b.y?a:b)
    if (Math.abs(summit.x-sx)>u*.055 || sy-summit.y>u*.055) {
        c.beginPath()
        c.moveTo(summit.x,summit.y)
        c.lineTo(summit.x,summit.y-u*.033)
        c.strokeStyle=sun; c.lineWidth=1; c.stroke()
        c.lineTo(summit.x+u*.019,summit.y-u*.028)
        c.lineTo(summit.x,summit.y-u*.022)
        c.fillStyle=sun; c.fill()
    }
}
function foreground(c,v,terrain,light) {
    const {clock,colors}=light
    const [,,,fog,,,rock,ink]=colors
    const w=v.width,h=v.height,u=v.u,sx=w-v.edge
    // A veil of mist separates the tree lines from the market ridge.
    const mist=c.createLinearGradient(0,h*.57,0,h*.9)
    mist.addColorStop(0,Qt.alpha(fog,0))
    const s=light.season
    mist.addColorStop(.67,Qt.alpha(fog,s ? .69+.09*s.autumn+.065*s.frost-.14*s.grass : .69))
    mist.addColorStop(1,rock)
    c.fillStyle=mist
    c.fillRect(0,h*.57,w,h*.43)
    for (let j=0;j<4;j++) {
        let trees=Colors.mix(rock,"#37706e",clock.day*.8)
        if (s) {
            trees=Colors.mix(trees,"#307043",s.grass*clock.day*.72)
            trees=Colors.mix(trees,"#a15427",s.autumn*clock.light*.87)
            trees=Colors.mix(trees,"#997342",s.dry*clock.light*.82)
            trees=Colors.mix(trees,light.powder,s.frost*.4)
        }
        const color=Colors.mix(trees,ink,.19+j*.27)
        const hill=x=>terrain.forest[j][Math.floor(x/2)]
        band(c,w,h,hill,color)
        c.beginPath()
        for (let i=0;i<500;i++) {
            const x=hash(i+374*j)*w
            const height=Math.min(47,u*(.005+.009*j)*(.3+hash(i+47)*1.2))
            pine(c,x,hill(x)+height*.1,height,i)
        }
        c.fillStyle=color
        c.fill()
        if (j===3) for(let i=0;i<46;i++) {
            const x=(i%2 ? hash(i)*.18 : 1-hash(i)*.15)*w
            if (Math.abs(x-sx)<=u*.061) continue
            const base=hill(x)+10, height=u*(.065+hash(i+21)*.20)
            c.beginPath()
            pine(c,x,base,height,i)
            c.fill()
            const cover=Sky.smooth(.22,.96,light.snow)*Sky.smooth(.10,.23,height/u)
            if (cover>0 && height>=48) {
                c.beginPath()
                pine(c,x,base,height,i,true)
                c.fillStyle=Qt.alpha(light.powder,.56*cover)
                c.fill()
                c.fillStyle=color
            }
        }
    }
}
function radial(c,x,y,r,color,strength) {
    const grad=c.createRadialGradient(x,y,0,x,y,r)
    grad.addColorStop(0,Qt.alpha(color,strength))
    grad.addColorStop(.21,Qt.alpha(color,strength*.54))
    grad.addColorStop(.52,Qt.alpha(color,strength*.16))
    grad.addColorStop(1,Qt.alpha(color,0))
    c.fillStyle=grad
    c.fillRect(x-r,y-r,2*r,2*r)
}
function dot(c,x,y,r,colour) {
    c.beginPath()
    c.arc(x,y,r,0,Math.PI*2)
    c.fillStyle=colour
    c.fill()
}
function line(c,x,y,xx,yy,col,lw) {
    c.beginPath()
    c.moveTo(x,y)
    c.lineTo(xx,yy)
    c.strokeStyle=col
    c.lineWidth=lw
    c.stroke()
}
function beacon(c,p) {
    c.save()
    c.scale(1,8.2)
    radial(c,0,-6,16,p.glow,.44)
    c.restore()
    const beam=c.createLinearGradient(0,0,0,-163)
    beam.addColorStop(0,p.light)
    beam.addColorStop(.14,p.core)
    beam.addColorStop(.36,p.line)
    beam.addColorStop(.68,Qt.alpha(p.line,.58))
    beam.addColorStop(1,Qt.alpha(p.line,0))
    line(c,0,0,0,-163,beam,2.4)
    radial(c,0,-4,45,p.glow,.58)
    radial(c,0,0,17,p.glow,.99)
    line(c,-13,0,13,0,Qt.alpha(p.light,.55),.9)
    dot(c,0,0,5.9,p.line)
    dot(c,0,0,4.2,p.core)
    dot(c,0,0,2.7,p.light)
}

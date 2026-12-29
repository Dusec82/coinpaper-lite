.pragma library
.import "data/SunCalc.mjs" as SunCalc
.import "Colors.js" as Colors

// Local wall-clock cycle. The sun never follows a market coordinate.
function smooth(a,b,n) {
    const f=Math.max(0,Math.min(1,(n-a)/(b-a)))
    return f*f*(3-2*f)
}
const rad=Math.PI/180

// Compress the celestial hemisphere onto the landscape. The view faces the noon
// Sun, so east is on the left, or on the right south of the equator.
// The Moon tilt is measured from the zenith and fits both views.
function project(body,aspect,south) {
    const altitude=body.altitude*rad
    const inset=.18+.27*(1-smooth(.9,1.7,aspect))
    const east=Math.sin(body.azimuth*rad)*Math.cos(altitude)
    return {
        x:inset+(.87-inset)*(.5+(south ? .5 : -.5)*east),
        y:.455-.35*Math.sin(altitude),
        visible:smooth(-.26,.45,body.altitude)
    }
}
function astronomical(now,aspect,city) {
    const date=new Date(now), south=city.lat<0
    const sun=SunCalc.getPosition(date,city.lat,city.lon)
    const body=SunCalc.getMoonPosition(date,city.lat,city.lon)
    const phase=SunCalc.getMoonIllumination(date)
    const moon=project(body,aspect,south)
    moon.fraction=phase.fraction
    moon.tilt=-(phase.angle-body.parallacticAngle)*rad-Math.PI/2
    const clock=project(sun,aspect,south)
    clock.light=smooth(-12,1,sun.altitude)
    clock.day=smooth(0,18,sun.altitude)
    clock.moon=moon
    // Quantize indirect light so the forest can reuse its cached texture.
    const strength=phase.fraction**2*smooth(0,35,body.altitude)*(1-clock.light)
    clock.moonlight=Math.round(32*strength)/32
    return clock
}
function position(now,aspect,city) {
    if (city) return astronomical(now,aspect,city)
    const d=new Date(now)
    const hour=d.getHours()+d.getMinutes()/60
    const phase=Math.max(0,Math.min(1,(hour-6)/12))
    const height=Math.sin(Math.PI*phase)
    const distance=Math.min(hour-6,18-hour)
    // Keep the morning sun clear of the quote on narrow displays.
    const inset=.18+.27*(1-smooth(.9,1.7,aspect))
    return {
        x:inset+(.87-inset)*phase, y:.475-.34*height,
        visible:smooth(0,.35,distance),
        light:smooth(-1.35,.4,distance),
        day:smooth(.15,2.4,distance)
    }
}
const night=["#060e1e","#142844","#486582","#465a79","#efcc97","#293f5d","#162841","#040b17"]
const day=["#3782b0","#87bed3","#ffefcd","#bfd3c7","#ffde91","#52819a","#254d62","#071f29"]

// Preserve the market tint, especially at dawn and dusk.
function palette(clock,weather,change) {
    const weight=.52*smooth(.25,5,Math.abs(change))
    return weather.map((hue,i)=>{
        const base=Colors.mix(night[i],hue,weight*.72)
        const dark=clock.moonlight ? Colors.mix(base,"#a4caff",
            clock.moonlight*[.035,.09,.16,.21,0,.13,.08,.025][i]) : base
        const bright=Colors.mix(day[i],hue,weight)
        const twilight=Colors.mix(hue,["#142b4c","#905e78","#ffbd77","#b88284",
            "#ffce7e","#74617a","#393853","#10182a"][i],.44)
        return Colors.mix(Colors.mix(dark,twilight,clock.light),bright,clock.day)
    })
}
function diffuse(c,x,y,r,tint,alpha) {
    const g=c.createRadialGradient(x,y,0,x,y,r)
    g.addColorStop(0,Qt.alpha(tint,alpha))
    g.addColorStop(.4,Qt.alpha(tint,alpha*.71))
    g.addColorStop(1,Qt.alpha(tint,0))
    c.fillStyle=g
    c.fillRect(x-r,y-r,2*r,2*r)
}
function cloudPath(c,puffs,w,h,k) {
    for (const [f,l,r,b] of puffs) {
        const yy=-l+k*.086, xx=f+.013*k
        c.moveTo((xx+r)*w,yy*h)
        c.ellipse((xx-r)*w,(yy-b)*h,r*2*w,b*2*h)
    }
    c.moveTo(1.05*w,-.155*h)
    c.ellipse(0,-.52*h,1.05*w,.73*h)
}
function cloudInteraction(c,puffs,w,h,opacity,moon) {
    if (!moon) return
    const x=moon.x-moon.cloudX, y=moon.y-moon.cloudY
    const reach=moon.r*2.8
    if (x<-reach || x>1.1*w+reach || y<-1.8*h-reach || y>.3*h+reach) return
    c.save()
    c.globalAlpha=1
    c.beginPath()
    for (let k=0;k<4;k++) {
        for (const [f,l,r,b] of puffs) {
            const yy=-l+k*.086, xx=f+.013*k
            const left=(xx-r)*w, top=(yy-b)*h, rx=r*w, ry=b*h
            const cx=left+rx, cy=top+ry
            const dx=Math.max(0,Math.abs(x-cx)-rx)
            const dy=Math.max(0,Math.abs(y-cy)-ry)
            if (dx*dx+dy*dy>reach*reach) continue
            c.moveTo((xx+r)*w,yy*h)
            c.ellipse(left,top,rx*2,ry*2)
        }
    }
    const shade=c.createRadialGradient(x,y,0,x,y,reach)
    const a=.26*opacity*moon.strength
    shade.addColorStop(0,Qt.alpha(moon.tint,a))
    shade.addColorStop(.38,Qt.alpha(moon.tint,a*.9))
    shade.addColorStop(1,Qt.alpha(moon.tint,0))
    c.fillStyle=shade
    c.fill()
    c.restore()
}
function cloud(c,x,y,w,h,opacity,seed,moon) {
    // Scale the geometry rather than the canvas transform. Large anisotropic
    // transforms make Qt rasterize these overlapping ellipses very slowly.
    c.save()
    c.translate(x,y)
    const puffs=[]
    for(let i=0;i<34;i++) {
        const f=i/33
        const rise=.3+.45*Math.sin(f*11+seed)+.15*Math.sin(23*f+2)
        const r=(.35+.64*Math.abs(Math.sin(seed*90+i*7.7)))*Math.pow(Math.sin(Math.PI*f),.48)
        puffs.push([f,r*(.5+rise),.035+.058*r,r*.52])
    }
    for (let k=0;k<4;k++){
        const g=c.createLinearGradient(0,-1.7*h,0,.26*h)
        g.addColorStop(0,Qt.alpha("#fffff4",opacity*.67))
        g.addColorStop(.55,Qt.alpha("#fffef1",opacity*.39))
        g.addColorStop(1,Qt.alpha("#e7f2ef",.015))
        c.fillStyle=g
        c.beginPath()
        cloudPath(c,puffs,w,h,k)
        c.fill()
    }
    if (moon) {
        moon.cloudX=x
        moon.cloudY=y
        cloudInteraction(c,puffs,w,h,opacity,moon)
    }
    c.restore()
}
function drawMoon(c,w,h,u,clock,colors) {
    const m=clock.moon
    if (!m.visible || m.fraction<.001) return
    const x=m.x*w,y=m.y*h,r=u*.019
    const es=.062*Math.pow(1-m.fraction,1.2)*(1-clock.light)*(1-clock.light)
    c.save()
    if (es>.0005) {
        const sg=c.createLinearGradient(0,0,0,h)
        sg.addColorStop(0,colors[0])
        sg.addColorStop(.34,colors[1])
        sg.addColorStop(.57,colors[2])
        sg.addColorStop(.86,colors[6])
        c.globalAlpha=m.visible
        c.fillStyle=sg
        c.beginPath()
        c.arc(x,y,r,0,Math.PI*2)
        c.fill()
    }
    c.globalAlpha=m.visible*(1-.68*clock.light)
    diffuse(c,x,y,u*.16,"#a0c9ff",.17*m.fraction*(1-clock.light))
    diffuse(c,x,y,u*.049,"#cfeaff",.27*m.fraction*(1-clock.light))
    c.translate(x,y)
    c.rotate(m.tilt)
    if (es>.0005) {
        const eg=c.createRadialGradient(-r*.22,0,0,0,0,r)
        eg.addColorStop(0,Qt.alpha("#8fb4dc",es))
        eg.addColorStop(.78,Qt.alpha("#8fb4dc",es*.92))
        eg.addColorStop(1,Qt.alpha("#8fb4dc",es*.74))
        c.fillStyle=eg
        c.beginPath()
        c.arc(0,0,r,0,Math.PI*2)
        c.fill()
    }
    c.beginPath()
    c.arc(0,0,r,-Math.PI/2,Math.PI/2)
    // Project the terminator as a half ellipse from bottom to top.
    for(let i=0;i<=48;i++) {
        const a=i*Math.PI/48
        c.lineTo(r*(1-2*m.fraction)*Math.sin(a),r*Math.cos(a))
    }
    c.closePath()
    c.fillStyle="#e1efff"
    c.fill()
    c.restore()
}
function draw(c,w,h,u,clock,colors) {
    const [top,air,haze,,warm,,rock]=colors
    const sky=c.createLinearGradient(0,0,0,h)
    sky.addColorStop(0,top)
    sky.addColorStop(.34,air)
    sky.addColorStop(.57,haze)
    sky.addColorStop(.86,rock)
    c.fillStyle=sky
    c.fillRect(0,0,w,h)
    c.save()
    if (clock.light<1) {
        c.globalAlpha=(1-clock.light)*(1-.62*(clock.moonlight || 0))
        const starCols=["#bcd8ff","#dbeaff","#f4f7ff","#ffe9c8","#ffd2a0"]
        const s=u/1080, horizonSpan=h*.5
        for(let i=0;i<850;i++) {
            const x=Math.abs((Math.sin(i*178.21)*23481.324)%1)*w
            const y=Math.abs((Math.sin(i*31.12)*9571.2)%1)*h*.48
            const a=Math.abs((Math.cos(i*.47)*3271.1)%1)
            const hCol=Math.abs((Math.sin(i*53.17+7.3)*19731.7)%1)
            const ci=hCol<.18?0:hCol<.42?1:hCol<.74?2:hCol<.92?3:4
            c.fillStyle=Qt.alpha(starCols[ci],(.20+.68*a*Math.sqrt(a))*(1-y/horizonSpan))
            const size=(.8+1.5*a*a*a)*s
            c.fillRect(x,y,size,size)
        }
    }
    if (clock.moon) {
        c.globalAlpha=1
        drawMoon(c,w,h,u,clock,colors)
    }
    else if (clock.light<1) {
        const mx=.667*w,my=.177*h
        diffuse(c,mx,my,u*.11,"#b8d5ff",.10)
        diffuse(c,mx,my,u*.032,"#cfeaff",.17)
        c.save()
        c.translate(mx,my)
        c.scale(u/1080,u/1080)
        c.rotate(.39)
        c.beginPath()
        c.arc(0,0,14,-Math.PI*.5,Math.PI*.5)
        c.bezierCurveTo(10,9,10,-10,0,-14)
        c.fillStyle="#deeffc"
        c.fill()
        c.restore()
    }
    const x=w*clock.x,y=h*clock.y
    if (clock.light>0) {
        c.globalAlpha=clock.light
        diffuse(c,.01*w,.065*h,.84*h,"#123957",.48)
        diffuse(c,x,y,u*.55,warm,.45)
        diffuse(c,x,y,u*.14,"#fff4bf",.49)
        c.globalAlpha=clock.visible
        c.beginPath()
        c.arc(x,y,u*.031,0,Math.PI*2)
        c.fillStyle=Colors.mix("#ffda91","#fffdeb",clock.day)
        c.fill()
    }
    c.globalAlpha=.12+.88*clock.day
    const m=clock.moon
    const lunar=m && m.visible && m.fraction>=.001 && clock.light<1 ? {
        x:m.x*w,y:m.y*h,r:u*.019,
        strength:m.visible*(1-clock.light),
        tint:m.y<.34 ? Colors.mix(colors[0],colors[1],m.y/.34) : colors[1]
    } : null
    cloud(c,.52*w,.225*h,.35*w,.046*h,.32,17,lunar)
    cloud(c,.81*w,.185*h,.32*w,.073*h,.43,23,lunar)
    cloud(c,.29*w,.31*h,.25*w,.026*h,.26,7,lunar)
    cloud(c,-.12*w,.377*h,.4*w,.061*h,.38,16,lunar)
    cloud(c,.64*w,.38*h,.276*w,.023*h,.19,11,lunar)
    cloud(c,.885*w,.36*h,.18*w,.024*h,.16,15,lunar)
    c.restore()
}

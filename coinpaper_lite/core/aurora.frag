#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float phase;
    float scaleY;
    float market;
    float ratio;
    vec2 endpoint;
    vec2 origin;
    float wave;
};
layout(binding=1) uniform sampler2D silkMap;

float hash(vec2 p) {
    vec3 v=fract(p.xyx*vec3(.1031,.1030,.0973));
    v+=dot(v,v.yzx+33.33);
    return fract((v.x+v.y)*v.z);
}
float stars(vec2 p) {
    vec2 q=floor(p);
    float h=hash(q);
    vec2 local=fract(p)-.17-.66*vec2(hash(q+13.),hash(q-16.));
    return step(.945,h)*(.19+.55*hash(q-3.))*exp(-dot(local,local)*1350.);
}
vec3 palette(vec3 down,vec3 neutral,vec3 up) {
    return mix(mix(neutral,down,max(0.,-market)),up,max(0.,market));
}
void main() {
    vec2 p=qt_TexCoord0;
    vec2 aspect=vec2(ratio,1.);
    vec2 q=p*aspect;
    float t=phase;
    // A taller output crops the sides of the light field, not the chart.
    vec2 uv=p;
    uv.x=.57+(p.x-.57)*mix(.63,1.,smoothstep(.45,1.52,ratio));
    vec2 drift=.009*vec2(sin(t+5.*p.y),cos(t+6.*p.x));
    float a=texture(silkMap,uv+drift).r;
    float b=texture(silkMap,uv-.74*drift.yx).g;
    float c=texture(silkMap,uv+vec2(.014*sin(2.*t),.006*cos(t+7.*p.x))).b;
    float haze = exp(-4.*length((p-vec2(.62,.42))*vec2(1.,.85)));
    vec3 core=palette(vec3(1.,.078,.19),vec3(.87,.64,.27),vec3(.032,.94,.46));
    vec3 edge=palette(vec3(.48,.05,.51),vec3(.45,.52,.65),vec3(.01,.57,.79));
    vec3 light=mix(core,edge,smoothstep(.62,1.,p.x)*.84);
    vec3 base=palette(vec3(.033,.011,.036),vec3(.025,.033,.049),vec3(.002,.047,.052));
    vec3 col=base + core*(.115*haze+.012);
    col+=mix(core,light,.8)*a*(1.12+.05*sin(2.*t))+light*b*.98+core*c*.7;
    col+=vec3(.91,.97,1.)*(.52*a*a*a+.25*b*b*b+.11*c*c*c);
    col*=.81+.19*smoothstep(.05,.4,p.x);
    col+=stars(q*32.)*(1.-smoothstep(.23,.71,p.y))*(.58+.42*light);
    float r=length((p-endpoint)*aspect)/max(.35,scaleY);
    col*=1.-.56*smoothstep(.57,.91,p.x)*(1.-smoothstep(.13,.25,p.y));
    float pulse=.5+.5*sin(t*12.);
    col+=core*exp(-r*78.)*(.25+.27*pulse);
    float ring=r-.025-.007*pulse;
    col+=core*(.09+.055*pulse)*exp(-abs(ring)*1050.);
    if (wave<1.) {
        float d=length((p-origin)*aspect)-wave*.41;
        col+=(core+.32)*.105*exp(-d*d*1350.)*sin(3.141593*wave)*(1.-wave);
    }
    col+=(hash(floor(q*1180.))-.5)*.006;
    fragColor=vec4(col,1.)*qt_Opacity;
}

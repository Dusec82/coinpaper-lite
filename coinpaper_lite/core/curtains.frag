#version 440
layout(location=0) in vec2 qt_TexCoord0;
layout(location=0) out vec4 fragColor;
layout(std140,binding=0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
};

// Cache three independent light fields. The live pass only needs texture reads.
float hash1(float x) { return fract(sin(x*42.793)*14843.253); }
float noise1(float x) {
    float i=floor(x);
    return mix(hash1(i),hash1(i+1.),smoothstep(0.,1.,fract(x)));
}
float silk(float t, float d, float width) {
    float z = d/width;
    float s = t + .008*sin(21.*t+z*.8) + .0016*sin(55.*t-z*.65);
    float threads = .42*noise1(s*65.)+.27*noise1(s*155.)+.18*noise1(s*419.)+.13*noise1(s*875.);
    float fold = .017*sin(35.*t) + .011*sin(59.*t+1.) + .009*noise1(90.*t);
    float h = z + fold;
    float rays = (.32+1.16*threads*threads) * smoothstep(-.045,.16,h)*exp(-max(0.,h)*1.64);
    float hem = .16*exp(-abs(h)*13.)+.19*exp(-abs(h)*2.1);
    return rays + hem;
}
void main() {
    vec2 p = qt_TexCoord0;
    float x=p.x, y=p.y;
    // Curving the fiber coordinate makes the folds converge on the horizon.
    float u=x+.29*y-.145 + .057*sin(10.*y+4.*x)+.046*sin(8.*x-4.*y);
    float a=.44-.69*(u-.37)-.055*sin(13.*(u-.34))-.065*sin(6.*(u-.34));
    a+=.088*exp(-pow(abs(u-.34)*17.,2.))-.275*smoothstep(.54,.77,u);
    float top=silk(u,a-y,.12+.065*sin(u*10.))
              * smoothstep(.29,.375,u)*(.61+.53*smoothstep(.45,.7,u));
    float v=x+.20*y-.1+.051*sin(14.*y+3.*x)+.038*sin(12.*x+5.*y);
    float b=.71-.79*(v-.39)+.036*sin(v*15.-3.2)+.052*sin(v*9.);
    float mid=silk(v,b-y,.167+.046*sin(v*24.))
             *smoothstep(.26,.64,v)*(.7+.30*sin(14.*v-2.));
    float w=x+.21*y+.046*sin(y*13.-4.*x);
    float c=.814+.063*sin(9.*w-1.6)-.12*smoothstep(.95,1.3,w);
    float floorLight=silk(w,c-y,.047)*smoothstep(.36,.79,w)*(.52+.28*sin(w*13.-.4));
    fragColor=vec4(top,mid,floorLight,1.)*qt_Opacity;
}

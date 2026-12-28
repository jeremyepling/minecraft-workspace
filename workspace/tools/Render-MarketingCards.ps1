$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Drawing
$font=[System.Collections.Generic.Dictionary[string,object]]::new([System.StringComparer]::Ordinal)
$job=Get-Content -LiteralPath job.json -Raw -Encoding utf8 | ConvertFrom-Json
$rows=@"
A 5 14 17 17 31 17 17 17
C 5 15 16 16 16 16 16 15
G 5 14 17 16 23 17 17 14
I 3 7 2 2 2 2 2 7
J 5 7 2 2 2 2 18 12
K 5 17 18 20 24 20 18 17
N 5 17 25 25 21 19 19 17
O 5 14 17 17 17 17 17 14
P 5 30 17 17 30 16 16 16
Q 5 14 17 17 17 21 18 13
R 5 30 17 17 30 20 18 17
U 5 17 17 17 17 17 17 14
V 5 17 17 17 17 17 10 4
W 5 17 17 17 21 21 27 17
X 5 17 17 10 4 10 17 17
Y 5 17 17 10 4 4 4 4
Z 5 31 1 2 4 8 16 31
j 3 1 0 1 1 1 1 1 5 2
q 5 0 0 15 17 17 17 15 1 1
z 4 0 0 15 1 6 8 15
0 5 14 17 19 21 25 17 14
1 3 2 6 2 2 2 2 7
2 5 14 17 1 2 4 8 31
3 5 30 1 1 14 1 1 30
4 5 2 6 10 18 31 2 2
5 5 31 16 16 30 1 1 30
6 5 14 16 16 30 17 17 14
7 5 31 1 2 4 8 8 8
8 5 14 17 17 14 17 17 14
9 5 14 17 17 15 1 1 14
& 5 12 18 20 8 21 18 13
! 1 1 1 1 1 1 0 1
- 3 0 0 0 7 0 0 0
. 1 0 0 0 0 0 0 1
, 2 0 0 0 0 0 1 2
' 1 1 1 0 0 0 0 0
B 5 30 17 17 30 17 17 30
H 5 17 17 17 31 17 17 17
D 5 30 17 17 17 17 17 30
E 5 31 16 16 30 16 16 31
F 5 31 16 16 30 16 16 16
L 5 16 16 16 16 16 16 31
M 5 17 27 21 21 17 17 17
S 5 15 16 16 14 1 1 30
T 5 31 4 4 4 4 4 4
a 5 0 0 14 1 15 17 15
b 5 16 16 30 17 17 17 30
c 4 0 0 7 8 8 8 7
d 5 1 1 15 17 17 17 15
e 5 0 0 14 17 31 16 15
f 4 3 4 15 4 4 4 4
g 5 0 0 15 17 17 17 15 1 14
h 5 16 16 30 17 17 17 17
i 1 1 0 1 1 1 1 1
k 4 8 8 9 10 12 10 9
l 2 2 2 2 2 2 2 1
m 5 0 0 26 21 21 21 21
n 5 0 0 30 17 17 17 17
o 5 0 0 14 17 17 17 14
p 5 0 0 30 17 17 17 30 16 16
r 4 0 0 11 12 8 8 8
s 4 0 0 7 8 6 1 14
t 4 4 4 15 4 4 4 3
u 5 0 0 17 17 17 17 15
v 5 0 0 17 17 17 10 4
w 5 0 0 17 17 21 21 10
x 5 0 0 17 10 4 10 17
y 5 0 0 17 17 17 17 15 1 14
? 5 14 17 1 2 4 0 4
"@
foreach ($row in $rows.Split([char]10)) {
    $cells=$row.Trim().Split(' ')
    $font.Add($cells[0],[int[]]$cells[1..($cells.Length-1)])
}
function New-Ink($hex,$opacity=255) {
    return [Drawing.SolidBrush]::new([Drawing.Color]::FromArgb($opacity,[Drawing.ColorTranslator]::FromHtml("#$hex")))
}
$ink=New-Ink $job.palette.ink
$shade=New-Ink $job.palette.shade
$edge=New-Ink $job.palette.edge
$face=New-Ink $job.palette.face 247
$rim=New-Ink $job.palette.rim
$drop=New-Ink $job.palette.drop 168
function Add-SteppedPanel($brush,[int]$x,[int]$y,[int]$w,[int]$h,[int]$r){
    $g.FillRectangle($brush,($x+2*$r),$y,($w-4*$r),$r)
    $g.FillRectangle($brush,($x+$r),($y+$r),($w-2*$r),$r)
    $g.FillRectangle($brush,$x,($y+2*$r),$w,($h-4*$r))
    $g.FillRectangle($brush,($x+$r),($y+$h-2*$r),($w-2*$r),$r)
    $g.FillRectangle($brush,($x+2*$r),($y+$h-$r),($w-4*$r),$r)
}
foreach($label in $job.labels) {
    $line=$label.text
    $bitmap=[Drawing.Bitmap]::new(1280,720,[Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g=[Drawing.Graphics]::FromImage($bitmap)
    $g.SmoothingMode='None'
    $g.Clear([Drawing.Color]::Transparent)
    $px=5
    $cw=0
    foreach($c in $line.ToCharArray()){
        if($c -eq ' '){$cw+=3*$px;continue}
        if(!$font.ContainsKey([string]$c)){throw "Missing glyph $c"}
        $cw+=($font[[string]$c][0]+1)*$px
    }
    $w=$cw+52
    if($w%2){$w++}
    $h=80
    $x=46; $y=604
    if($w -gt 1188){throw "Caption too long: $line"}
    if($label.position -eq 'top-right'){$x=1280-46-$w;$y=40}
    Add-SteppedPanel $drop $x ($y+5) $w $h 5
    Add-SteppedPanel $edge $x $y $w $h 5
    Add-SteppedPanel $rim ($x+4) ($y+4) ($w-8) ($h-8) 4
    Add-SteppedPanel $face ($x+6) ($y+6) ($w-12) ($h-12) 3
    foreach($layer in @(1,0)){
        $left=$x+27+3*$layer
        $top=$y+18+4*$layer
        for ($k=0;$k -lt $line.Length;$k++) {
            $letter=[string]$line[$k]
            if($letter -eq ' '){$left+=3*$px;continue}
            $a=$font[$letter]
            $brush=if($layer){$shade}else{$ink}
            for($j=1;$j -lt $a.Count;$j++){
                for($i=0;$i -lt $a[0];$i++) {
                    if ($a[$j] -band (1 -shl ($a[0]-1-$i))){
                        $g.FillRectangle($brush,($left+$px*$i),($top+$px*($j-1)),($px+1),$px)
                    }
                }
            }
            $left+=($a[0]+1)*$px
        }
    }
    $bitmap.Save((Join-Path $PWD ($label.id+'.png')),[Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose();$bitmap.Dispose()
}
foreach($brush in @($ink,$shade,$edge,$face,$rim,$drop)) { $brush.Dispose() }

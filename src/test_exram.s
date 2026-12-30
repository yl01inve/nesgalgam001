; Minimal MMC5 ExRAM mode-1 validation ROM (master test).
        .setcpu "6502"
PPUCTRL   = $2000
PPUMASK   = $2001
PPUSTATUS = $2002
PPUADDR   = $2006
PPUDATA   = $2007

        .segment "CODE"
reset:
        sei
        cld
        ldx #$FF
        txs
        ; map code page 31 (16K) at $C000-$FFFF and data page 0 at $8000
        lda #1
        sta $5100
        lda #$BE
        sta $5117
        lda #$80
        sta $5115
        lda #0
        sta PPUCTRL
        sta PPUMASK
        bit PPUSTATUS
w1:     bit PPUSTATUS
        bpl w1
w2:     bit PPUSTATUS
        bpl w2
        ; --- MMC5 ---
        lda #1
        sta $5100           ; PRG mode 1 (16K + 16K)
        lda #3
        sta $5101           ; CHR mode 3 (1K banks)
        lda #1
        sta $5104           ; ExRAM mode 1 (extended attributes)
        lda #0
        sta $5105           ; nametable mapping -> CIRAM A
        sta $5130           ; window 0
        lda #$80
        sta $5115           ; $8000 = data page 0
        lda #$BE
        sta $5117           ; $C000 = code page 31
        sta $5128
        sta $5129
        sta $512A
        sta $512B
        ; --- palette ---
        lda #$3F
        sta PPUADDR
        lda #$00
        sta PPUADDR
        ldx #0
:       lda pal,x
        sta PPUDATA
        inx
        cpx #16
        bne :-
        ; --- ExRAM: 1024 bytes = bank0/pal0 ---
        lda #0
        ldx #0
        ldy #4
e1:     sta $5C00,x
        inx
        bne e1
        dey
        bne e1
        ; --- nametable: fill all with tile 2 ---
        lda #$20
        sta PPUADDR
        lda #$00
        sta PPUADDR
        lda #2
        ldx #0
        ldy #4
n1:     sta PPUDATA
        inx
        bne n1
        dey
        bne n1
        ; --- overwrite first 32 tiles with alternating 0/1 ---
        lda #$20
        sta PPUADDR
        lda #$00
        sta PPUADDR
        ldx #0
:       txa
        and #1
        sta PPUDATA
        inx
        cpx #32
        bne :-
        ; --- enable ---
        lda #$0A            ; bg on, left clip
        sta PPUMASK
        lda #$00
        sta PPUCTRL
loop:   jmp loop

pal:    .byte $0F,$30,$16,$1A,  0,0,0,0, 0,0,0,0, 0,0,0,0

        .segment "VECTORS"
        .word reset
        .word reset
        .word reset

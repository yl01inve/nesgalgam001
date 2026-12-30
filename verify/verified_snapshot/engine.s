; engine.s -- nesgalgam001 MMC5 screen engine (worker A, stage 1)
;
; PRG layout (512 KiB = 32 x 16 KiB banks):
;   bank 0..30  $8000-$BFFF  switchable via $5115  -> screen data blob
;   bank 31     $C000-$FFFF  fixed via $5117=$BE   -> this code + vectors
;
; Boot trap (supervisor/master.log): at power-on jsnes MMC5 is in PRG mode 3
; with $5117=$FF, so only $E000-$FFFF is ROM.  The cc65 crt0 reset entry
; therefore lands at $E000, and we immediately set PRG mode 1 + $5117=$BE so
; the fixed bank really is bank 31 and $8000 can be switched.
;
; Screen data blob (tools/build.py):
;   $0000  N*4 bytes  index: off_lo, off_mid, off_hi, win
;   ...    records    PackBits(nt 960) + PackBits(exram 960)
;   ...    glyph table (window 0..3: cnt LE, cnt x [char LE16, bank, tile])
;   `off` is an absolute byte offset from the start of bank 0.
;
; PackBits variant:
;   0x00..0x7F : copy (c+1) literal bytes
;   0x80..0xFF : repeat next byte (c-0x80)+1 times
;
; ExRAM note: jsnes MMC5 modes 0/1 only latch ExRAM writes while rendering,
; so we fill ExRAM in mode 2 (general-purpose RAM, always writable) and then
; switch to mode 1 (extended attributes) for rendering.
        .setcpu "6502"

; ------------------------------------------------------------------ zeropage
        .segment "ZEROPAGE"
ptr_lo:    .res 1
ptr_hi:    .res 1
exptr:     .res 2
outcnt:    .res 2
n:         .res 1
val:       .res 1
data_bank: .res 1
win_var:   .res 1
pad:       .res 1
pad_last:  .res 1
tmp:       .res 1
off0:      .res 1
off1:      .res 1
off2:      .res 1
idxlo:     .res 1
idxhi:     .res 1

        .segment "BSS"
        .export _screen_idx
_screen_idx: .res 2

; ------------------------------------------------------------------- rodata
        .segment "RODATA"
palette:
        .byte $0F,$20,$30,$10, $0F,$00,$07,$16, $0F,$36,$37,$10, $0F,$30,$10,$0C

; --------------------------------------------------------------------- code
        .segment "CODE"
        .export _engine_init
        .export _engine_load
        .export _engine_poll

; void engine_init(void)
_engine_init:
        lda #1
        sta $5100           ; PRG mode 1 (16K switch @$8000 + fixed @$C000)
        lda #3
        sta $5101           ; CHR mode 3 (1K banks; ExRAM overrides BG)
        lda #0
        sta $5105           ; nametable $2000 -> CIRAM A
        sta $5130           ; CHR window 0
        lda #$80
        sta $5115           ; $8000 = 16K bank 0 (data blob)
        lda #$BE
        sta $5117           ; $C000 = 16K bank 31 (this code), fixed
        lda #0
        sta $2000
        sta $2001           ; PPU off
        lda #2
        sta $5104           ; ExRAM general-purpose RAM (writable)
        lda #0
        sta pad_last
        rts

; void engine_load(void)  -- reads global _screen_idx (16-bit)
_engine_load:
        ; --- PPU off
        lda #0
        sta $2001
        ; --- ptr = $8000 + idx*4  (index table at blob offset 0)
        lda #$80
        sta $5115           ; always start from bank 0
        lda _screen_idx
        sta idxlo
        lda _screen_idx+1
        sta idxhi
        lda idxlo
        asl a
        rol idxhi
        asl a
        rol idxhi
        sta ptr_lo
        lda idxhi
        clc
        adc #$80
        sta ptr_hi
        ldy #0
        lda (ptr_lo),y
        sta off0
        iny
        lda (ptr_lo),y
        sta off1
        iny
        lda (ptr_lo),y
        sta off2
        iny
        lda (ptr_lo),y
        sta win_var
        ; --- absolute offset -> $8000 pointer + 16K data bank
        lda off0
        sta ptr_lo
        lda off1
        and #$3F
        ora #$80
        sta ptr_hi
        lda off1
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        sta data_bank
        lda off2
        asl a
        asl a
        ora data_bank
        sta data_bank
        asl a
        ora #$80
        sta $5115
        ; --- ExRAM to plain RAM mode so it is writable
        lda #2
        sta $5104
        ; --- palette -> $3F00
        lda #$3F
        sta $2006
        lda #$00
        sta $2006
        ldx #0
:       lda palette,x
        sta $2007
        inx
        cpx #16
        bne :-
        ; --- nametable -> $2000
        lda #$20
        sta $2006
        lda #$00
        sta $2006
        jsr decode_nt
        ; --- ExRAM -> $5C00
        lda #$00
        sta exptr
        lda #$5C
        sta exptr+1
        jsr decode_ex
        ; --- CHR window + extended attributes + scrolling + PPU on
        lda win_var
        sta $5130
        lda #1
        sta $5104
        lda #0
        sta $2000
        sta $2005
        sta $2005
        lda #$0E            ; bg on, left column visible (bg+sprite clip off)
        sta $2001
        rts

; unsigned char engine_poll(void)
; waits for vblank, reads pad 1, returns newly pressed buttons as a bitmask
; (bit0 A, bit1 B, bit2 SELECT, bit3 START, bit4 UP, bit5 DOWN,
;  bit6 LEFT, bit7 RIGHT).
_engine_poll:
@wait:
        bit $2002
        bpl @wait
        lda #1
        sta $4016
        lda #0
        sta $4016
        ldx #8
        lda #0
        sta pad
@rd:
        lda $4016
        lsr a
        rol pad
        dex
        bne @rd
        lda pad
        sta tmp
        lda pad_last
        eor #$FF
        and tmp
        sta tmp
        lda pad
        sta pad_last
        lda tmp
        rts

; ------------------------------------------------------- PackBits decoding
; read one compressed byte from the banked blob into A
read_byte:
        lda ptr_hi
        and #$40            ; crossed from $BFFF to $C000 ?
        beq @same
        inc data_bank
        lda data_bank
        asl a
        ora #$80
        sta $5115
        lda #$80
        sta ptr_hi
        lda #$00
        sta ptr_lo
@same:
        ldy #0
        lda (ptr_lo),y
        inc ptr_lo
        bne :+
        inc ptr_hi
:       rts

; 16-bit decrement of outcnt
dec_out:
        lda outcnt
        bne :+
        dec outcnt+1
:       dec outcnt
        rts

; decode exactly 960 bytes to PPUDATA
decode_nt:
        lda #$C0
        sta outcnt
        lda #$03
        sta outcnt+1
@loop:
        lda outcnt
        ora outcnt+1
        beq @done
        jsr read_byte
        cmp #$80
        bcs @run
        clc
        adc #1
        sta n
@lit:
        jsr read_byte
        sta $2007
        jsr dec_out
        dec n
        bne @lit
        jmp @loop
@run:
        and #$7F
        clc
        adc #1
        sta n
        jsr read_byte
        sta val
@runl:
        lda val
        sta $2007
        jsr dec_out
        dec n
        bne @runl
        jmp @loop
@done:
        rts

; decode exactly 960 bytes to ExRAM at $5C00
decode_ex:
        lda #$C0
        sta outcnt
        lda #$03
        sta outcnt+1
@loop:
        lda outcnt
        ora outcnt+1
        beq @done
        jsr read_byte
        cmp #$80
        bcs @run
        clc
        adc #1
        sta n
@lit:
        jsr read_byte
        jsr out_ex
        jsr dec_out
        dec n
        bne @lit
        jmp @loop
@run:
        and #$7F
        clc
        adc #1
        sta n
        jsr read_byte
        sta val
@runl:
        lda val
        jsr out_ex
        jsr dec_out
        dec n
        bne @runl
        jmp @loop
@done:
        rts

out_ex:
        ldy #0
        sta (exptr),y
        inc exptr
        bne :+
        inc exptr+1
:       rts

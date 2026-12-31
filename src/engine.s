; engine.s -- nesgalgam001 MMC5 screen engine + text/flow streaming (worker A)
;
; PRG layout (512 KiB = 32 x 16 KiB banks):
;   bank 0..30  $8000-$BFFF  switchable via $5115  -> screen/story blob
;   bank 31     $C000-$FFFF  fixed via $5117=$BE   -> this code + vectors
;
; Boot trap: at power-on jsnes MMC5 is in PRG mode 3 with $5117=$FF, so only
; $E000-$FFFF is ROM.  The cc65 crt0 reset entry therefore lands at $E000, and
; we immediately set PRG mode 1 + $5117=$BE so the fixed bank really is bank 31
; and $8000 can be switched.
;
; --- data blob (built by tools/build.py) -----------------------------------
;   $0000  3 bytes   text table offset (LE 24-bit)
;   $0003  3 bytes   flow program-table offset (LE 24-bit)
;   $0006  2 bytes   number of text records (LE)
;   $0008  1 byte    number of flow programs
;   $000E  2 bytes   title screen index (LE)
;   $0010  80 bytes  digit glyphs: win(4) x digit(0..9) x [bank,tile]
;   $0060  24 bytes  label glyphs: win(4) x "好感度"(3) x [bank,tile]
;   $0078  8 bytes   cursor glyphs: win(4) x [bank,tile]
;   $0080 56 bytes   gallery glyphs: win(4) x "按B圖片回顧/" x [bank,tile]
;   $00B8  2 bytes   number of screens (LE)
;   $00C0 24 bytes   select table: 6 x u16 screen + 6 x u16 name text (LE)
;   $00E0  N*4 bytes index: off_lo, off_mid, off_hi, win
;   ...    records    PackBits(nt 960) + PackBits(exram 960)
;   ...    glyph table (window 0..3: cnt LE, cnt x [char LE16, bank, tile])
;   ...    text table (fixed 64-byte records, see below)
;   ...    program table (12 x 3-byte offsets into flow)
;   ...    flow bytecode
;   ...    16 bytes   global palette copy
;
; Text record (64 bytes, fixed):
;   +0  win
;   +1  nlines (always 2 in this build)
;   +2  line0 nchars, then nchars x [bank, tile_base]
;   ... line1 likewise
;   remaining bytes unused.
;
; Flow bytecode:
;   0x00 END
;   0x01 TEXT   : u16 screen, u16 text_id (0xFFFF = no text)
;   0x02 CHOICE : u16 screen, u16 sel_text, u16 unsel_text,
;                 u8 whom, u8 deltaA, u8 deltaB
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
p_lo:      .res 1
p_hi:      .res 1
p_bank:    .res 1
f_lo:      .res 1
f_hi:      .res 1
f_bank:    .res 1
t_lo:      .res 1
t_hi:      .res 1
t_bank:    .res 1
toff0:     .res 1
toff1:     .res 1
toff2:     .res 1
poff0:     .res 1
poff1:     .res 1
poff2:     .res 1
r0:        .res 1
r1:        .res 1

        .segment "BSS"
        .export _screen_idx
_screen_idx:  .res 2
        .export _text_id
_text_id:     .res 2
        .export _flow_prog
_flow_prog:   .res 1
        .export _cur_win
_cur_win:     .res 1
        .export _title_idx
_title_idx:   .res 2
        .export _glyph_digits
_glyph_digits: .res 80
        .export _glyph_label
_glyph_label: .res 24
        .export _gallery_glyphs
_gallery_glyphs: .res 56
        .export _n_screens
_n_screens:   .res 2
        .export _select_screen
_select_screen: .res 12
        .export _select_text
_select_text:   .res 12

; ------------------------------------------------------------------- rodata
        .segment "RODATA"
palette:
        .byte $0F,$30,$30,$30, $0F,$30,$30,$30, $0F,$30,$30,$30, $0F,$30,$30,$30

; --------------------------------------------------------------------- code
        .segment "CODE"
        .export _engine_init
        .export _engine_load
        .export _engine_poll
        .export _engine_text_start
        .export _engine_seq_next
        .export _engine_flow_start
        .export _engine_flow_next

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
        ; ---- read blob header (bank 0 at $8000) ----
        lda #$80
        sta $5115
        lda $8000
        sta toff0
        lda $8001
        sta toff1
        lda $8002
        sta toff2
        lda $8003
        sta poff0
        lda $8004
        sta poff1
        lda $8005
        sta poff2
        lda $800E
        sta _title_idx
        lda $800F
        sta _title_idx+1
        ldx #0
@dloop: lda $8010,x
        sta _glyph_digits,x
        inx
        cpx #80
        bne @dloop
        ldx #0
@lloop: lda $8060,x
        sta _glyph_label,x
        inx
        cpx #24
        bne @lloop
        ldx #0
@galoop: lda $8080,x
        sta _gallery_glyphs,x
        inx
        cpx #56
        bne @galoop
        lda $80B8
        sta _n_screens
        lda $80B9
        sta _n_screens+1
        ldx #0
@seloop: lda $80C0,x
        sta _select_screen,x
        inx
        cpx #24
        bne @seloop
        rts

; void engine_load(void)  -- reads global _screen_idx (16-bit)
_engine_load:
        ; --- PPU off
        lda #0
        sta $2001
        ; --- ptr = $8000 + 128 + idx*4  (index table after 128-byte header)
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
        lda ptr_lo
        clc
        adc #$E0            ; + 224 header bytes (index table @0x00E0)
        sta ptr_lo
        lda ptr_hi
        adc #$00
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
        sta _cur_win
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
; waits for vblank, reads pad 1, returns newly pressed buttons as a bitmask.
; NOTE: the eight `lsr a / rol pad` iterations shift the first controller bit
; (A) up to bit 7, so the real order is
;   bit7 A, bit6 B, bit5 SELECT, bit4 START, bit3 UP, bit2 DOWN,
;   bit1 LEFT, bit0 RIGHT.
; (The older comment here claimed bit0 A .. bit7 RIGHT, which is reversed.)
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

; --------------------------------------------------------------------------
; generic sequential blob pointer helpers
; --------------------------------------------------------------------------
; set_ptr_from_off: off0/off1/off2 -> p_lo/p_hi/p_bank + $5115
set_ptr_from_off:
        lda off0
        sta p_lo
        lda off1
        and #$3F
        ora #$80
        sta p_hi
        lda off1
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        lsr a
        sta p_bank
        lda off2
        asl a
        asl a
        ora p_bank
        sta p_bank
        asl a
        ora #$80
        sta $5115
        rts

; read one byte from p_lo/p_hi/p_bank, auto bank-crossing
read_seq:
        lda p_bank
        asl a
        ora #$80
        sta $5115           ; apply the pointer's bank before reading
        lda p_hi
        and #$40
        beq @same
        inc p_bank
        lda p_bank
        asl a
        ora #$80
        sta $5115
        lda #$80
        sta p_hi
        lda #$00
        sta p_lo
@same:
        ldy #0
        lda (p_lo),y
        inc p_lo
        bne :+
        inc p_hi
:       rts

; void engine_text_start(void) -- uses global _text_id (u16).
; record offset = text_off + text_id*64
_engine_text_start:
        lda _text_id
        and #$3F
        asl a
        asl a
        asl a
        asl a
        asl a
        asl a
        sta r0              ; (tid_lo << 6) & 0xFF
        lda _text_id
        lsr a
        lsr a
        sta r1              ; tid_lo >> 2
        lda _text_id+1
        asl a
        asl a
        asl a
        asl a
        asl a
        asl a
        ora r1
        sta r1
        ; add text_off
        lda r0
        clc
        adc toff0
        sta off0
        lda r1
        adc toff1
        sta off1
        lda toff2
        adc #$00
        sta off2
        jsr set_ptr_from_off
        lda p_lo
        sta t_lo
        lda p_hi
        sta t_hi
        lda p_bank
        sta t_bank
        rts

; unsigned char engine_seq_next(void) -- next byte of current text record
_engine_seq_next:
        lda t_lo
        sta p_lo
        lda t_hi
        sta p_hi
        lda t_bank
        sta p_bank
        jsr read_seq
        pha
        lda p_lo
        sta t_lo
        lda p_hi
        sta t_hi
        lda p_bank
        sta t_bank
        pla
        rts

; void engine_flow_start(void) -- uses global _flow_prog (u8).
; program offset = flow_table[prog] (3 bytes)
_engine_flow_start:
        ; addr = poff + prog*3
        lda _flow_prog
        sta r0
        lda #0
        sta r1
        asl r0              ; *2
        rol r1
        lda r0
        clc
        adc _flow_prog      ; +prog => *3
        sta r0
        lda r1
        adc #0
        sta r1
        lda r0
        clc
        adc poff0
        sta off0
        lda r1
        adc poff1
        sta off1
        lda poff2
        adc #0
        sta off2
        jsr set_ptr_from_off
        ; read 3 bytes (absolute blob offset) into off0/off1/off2
        jsr read_seq
        sta off0
        jsr read_seq
        sta off1
        jsr read_seq
        sta off2
        ; convert that absolute offset into the p_* pointer form
        jsr set_ptr_from_off
        lda p_lo
        sta f_lo
        lda p_hi
        sta f_hi
        lda p_bank
        sta f_bank
        rts

; unsigned char engine_flow_next(void)
_engine_flow_next:
        lda f_lo
        sta p_lo
        lda f_hi
        sta p_hi
        lda f_bank
        sta p_bank
        jsr read_seq
        pha
        lda p_lo
        sta f_lo
        lda p_hi
        sta f_hi
        lda p_bank
        sta f_bank
        pla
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

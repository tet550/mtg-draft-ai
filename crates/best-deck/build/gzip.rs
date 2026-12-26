//! gzip（RFC 1952）と DEFLATE（RFC 1951）の展開。ビルドのときに packs.csv.gz を読むためのもの。

const LENGTH_BASE: [u16; 29] = [
    3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31, 35, 43, 51, 59, 67, 83, 99, 115, 131,
    163, 195, 227, 258,
];
const LENGTH_EXTRA: [u8; 29] = [
    0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2, 3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0,
];
const DISTANCE_BASE: [u16; 30] = [
    1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193, 257, 385, 513, 769, 1025, 1537,
    2049, 3073, 4097, 6145, 8193, 12289, 16385, 24577,
];
const DISTANCE_EXTRA: [u8; 30] = [
    0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13,
    13,
];
/// 符号長の符号長が並ぶ順。
const CODE_ORDER: [usize; 19] = [
    16, 17, 18, 0, 8, 7, 9, 6, 10, 5, 11, 4, 12, 3, 13, 2, 14, 1, 15,
];

/// gzip を展開する。複数のメンバーがあればつなげる。各メンバーの CRC32 と長さを確かめる。
pub fn decompress(data: &[u8]) -> Result<Vec<u8>, String> {
    let short = || "gzip のデータが途中で終わっています".to_string();
    // 最後のメンバーの元の長さ（2^32 で割った余り）を、出力の容量の目安にする。
    let hint = data.len().checked_sub(4).map_or(0, |at| {
        u32::from_le_bytes(data[at..].try_into().unwrap_or([0; 4])) as usize
    });
    let mut out = Vec::with_capacity(hint);
    let mut pos = 0;
    while pos < data.len() {
        let header = data.get(pos..pos + 10).ok_or_else(short)?;
        if header[..3] != [0x1f, 0x8b, 8] {
            return Err("gzip 形式ではありません".to_string());
        }
        let flags = header[3];
        let mut at = pos + 10;
        if flags & 4 != 0 {
            let extra = data.get(at..at + 2).ok_or_else(short)?;
            at += 2 + u16::from_le_bytes([extra[0], extra[1]]) as usize;
        }
        for flag in [8, 16] {
            if flags & flag != 0 {
                at += data
                    .get(at..)
                    .and_then(|rest| rest.iter().position(|&b| b == 0))
                    .ok_or_else(short)?
                    + 1;
            }
        }
        if flags & 2 != 0 {
            at += 2;
        }
        let start = out.len();
        at += inflate(data.get(at..).ok_or_else(short)?, &mut out)?;
        let trailer = data.get(at..at + 8).ok_or_else(short)?;
        let crc = u32::from_le_bytes(trailer[..4].try_into().unwrap());
        let size = u32::from_le_bytes(trailer[4..].try_into().unwrap());
        if crc32(&out[start..]) != crc || (out.len() - start) as u32 != size {
            return Err("gzip の検査値が合いません".to_string());
        }
        pos = at + 8;
    }
    Ok(out)
}

/// 下位ビットから読むビット列。
struct Bits<'a> {
    data: &'a [u8],
    pos: usize,
    buf: u64,
    count: u32,
}

impl<'a> Bits<'a> {
    fn new(data: &'a [u8]) -> Self {
        Bits {
            data,
            pos: 0,
            buf: 0,
            count: 0,
        }
    }

    /// 56ビット以上をためる。データの終わりの先は0で埋め、読みすぎは最後に確かめる。
    #[inline]
    fn refill(&mut self) {
        if let Some(word) = self.data.get(self.pos..self.pos + 8) {
            // 8バイトをまとめて足す。取り込まなかった上位のビットも次に読むビットと同じなので、重ねても壊れない。
            self.buf |= u64::from_le_bytes(word.try_into().unwrap()) << self.count;
            let taken = (63 - self.count) / 8;
            self.pos += taken as usize;
            self.count += taken * 8;
        } else {
            while self.count <= 56 {
                self.buf |= (self.data.get(self.pos).copied().unwrap_or(0) as u64) << self.count;
                self.pos += 1;
                self.count += 8;
            }
        }
    }

    #[inline]
    fn take(&mut self, n: u32) -> u32 {
        if self.count < n {
            self.refill();
        }
        let value = (self.buf & ((1u64 << n) - 1)) as u32;
        self.buf >>= n;
        self.count -= n;
        value
    }

    /// 次のバイトの位置（ビットを読み終えたあと、バイト境界にそろえてから呼ぶ）。
    fn byte_pos(&mut self) -> usize {
        let partial = self.count % 8;
        self.take(partial);
        self.pos - (self.count / 8) as usize
    }
}

/// 正準ハフマン符号の表。添字は次の bits ビット、値は（記号 << 4 | 符号長）。0 は使われない符号。
struct Huffman {
    table: Vec<u32>,
    bits: u32,
}

impl Huffman {
    fn new(lengths: &[u8]) -> Result<Huffman, String> {
        let bits = lengths.iter().copied().max().unwrap_or(0).max(1) as u32;
        let mut count = [0u32; 16];
        for &length in lengths {
            count[length as usize] += 1;
        }
        count[0] = 0;
        let mut left = 1i32;
        let mut next = [0u32; 16];
        let mut code = 0;
        for length in 1..16 {
            left = (left << 1) - count[length] as i32;
            if left < 0 {
                return Err("DEFLATE の符号表が不正です".to_string());
            }
            code = (code + count[length - 1]) << 1;
            next[length] = code;
        }
        let mut table = vec![0u32; 1 << bits];
        for (symbol, &length) in lengths.iter().enumerate() {
            if length == 0 {
                continue;
            }
            let length = length as u32;
            let code = next[length as usize];
            next[length as usize] += 1;
            let entry = (symbol as u32) << 4 | length;
            let mut index = (code.reverse_bits() >> (32 - length)) as usize;
            while index < table.len() {
                table[index] = entry;
                index += 1 << length;
            }
        }
        Ok(Huffman { table, bits })
    }

    #[inline]
    fn decode(&self, input: &mut Bits) -> Result<usize, String> {
        if input.count < self.bits {
            input.refill();
        }
        let entry = self.table[(input.buf & ((1u64 << self.bits) - 1)) as usize];
        let length = entry & 15;
        if length == 0 {
            return Err("DEFLATE の符号が不正です".to_string());
        }
        input.buf >>= length;
        input.count -= length;
        Ok((entry >> 4) as usize)
    }
}

/// DEFLATE を展開して out に足し、読んだバイト数を返す。
fn inflate(data: &[u8], out: &mut Vec<u8>) -> Result<usize, String> {
    let mut input = Bits::new(data);
    loop {
        let last = input.take(1) == 1;
        match input.take(2) {
            0 => {
                let partial = input.count % 8;
                input.take(partial);
                let length = input.take(16);
                if length != !input.take(16) & 0xFFFF {
                    return Err("DEFLATE の非圧縮ブロックの長さが不正です".to_string());
                }
                for _ in 0..length {
                    out.push(input.take(8) as u8);
                }
            }
            1 => {
                let mut lengths = [8u8; 288];
                lengths[144..256].fill(9);
                lengths[256..280].fill(7);
                block(
                    &mut input,
                    out,
                    &Huffman::new(&lengths)?,
                    &Huffman::new(&[5; 30])?,
                )?;
            }
            2 => {
                let (literal, distance) = dynamic(&mut input)?;
                block(&mut input, out, &literal, &distance)?;
            }
            _ => return Err("DEFLATE のブロックの種類が不正です".to_string()),
        }
        if last {
            break;
        }
    }
    let end = input.byte_pos();
    if end > data.len() {
        return Err("DEFLATE のデータが途中で終わっています".to_string());
    }
    Ok(end)
}

fn dynamic(input: &mut Bits) -> Result<(Huffman, Huffman), String> {
    let literals = input.take(5) as usize + 257;
    let distances = input.take(5) as usize + 1;
    let codes = input.take(4) as usize + 4;
    let mut code_lengths = [0u8; 19];
    for &symbol in &CODE_ORDER[..codes] {
        code_lengths[symbol] = input.take(3) as u8;
    }
    let code = Huffman::new(&code_lengths)?;
    let mut lengths = vec![0u8; literals + distances];
    let mut i = 0;
    while i < lengths.len() {
        let (value, repeat) = match code.decode(input)? {
            symbol @ 0..=15 => (symbol as u8, 1),
            16 if i > 0 => (lengths[i - 1], 3 + input.take(2) as usize),
            17 => (0, 3 + input.take(3) as usize),
            18 => (0, 11 + input.take(7) as usize),
            _ => return Err("DEFLATE の符号長が不正です".to_string()),
        };
        if i + repeat > lengths.len() {
            return Err("DEFLATE の符号長が多すぎます".to_string());
        }
        lengths[i..i + repeat].fill(value);
        i += repeat;
    }
    if lengths[256] == 0 {
        return Err("DEFLATE にブロックの終わりの符号がありません".to_string());
    }
    Ok((
        Huffman::new(&lengths[..literals])?,
        Huffman::new(&lengths[literals..])?,
    ))
}

fn block(
    input: &mut Bits,
    out: &mut Vec<u8>,
    literal: &Huffman,
    distance: &Huffman,
) -> Result<(), String> {
    loop {
        let symbol = literal.decode(input)?;
        if symbol < 256 {
            out.push(symbol as u8);
            continue;
        }
        if symbol == 256 {
            return Ok(());
        }
        let k = symbol - 257;
        if k >= LENGTH_BASE.len() {
            return Err("DEFLATE の長さの符号が不正です".to_string());
        }
        let length = LENGTH_BASE[k] as usize + input.take(LENGTH_EXTRA[k] as u32) as usize;
        let d = distance.decode(input)?;
        if d >= DISTANCE_BASE.len() {
            return Err("DEFLATE の距離の符号が不正です".to_string());
        }
        let back = DISTANCE_BASE[d] as usize + input.take(DISTANCE_EXTRA[d] as u32) as usize;
        if back > out.len() {
            return Err("DEFLATE の距離が出力より長いです".to_string());
        }
        let start = out.len() - back;
        if back >= length {
            out.extend_from_within(start..start + length);
        } else {
            for k in start..start + length {
                out.push(out[k]);
            }
        }
    }
}

const CRC_TABLES: [[u32; 256]; 8] = {
    let mut tables = [[0u32; 256]; 8];
    let mut i = 0;
    while i < 256 {
        let mut crc = i as u32;
        let mut bit = 0;
        while bit < 8 {
            crc = if crc & 1 != 0 {
                0xEDB8_8320 ^ (crc >> 1)
            } else {
                crc >> 1
            };
            bit += 1;
        }
        tables[0][i] = crc;
        i += 1;
    }
    let mut t = 1;
    while t < 8 {
        let mut i = 0;
        while i < 256 {
            let previous = tables[t - 1][i];
            tables[t][i] = (previous >> 8) ^ tables[0][(previous & 0xFF) as usize];
            i += 1;
        }
        t += 1;
    }
    tables
};

/// CRC32（gzip と同じ多項式）。8バイトずつ表を引く。
fn crc32(data: &[u8]) -> u32 {
    let t = &CRC_TABLES;
    let mut crc = !0u32;
    let (chunks, rest) = data.as_chunks::<8>();
    for chunk in chunks {
        let low = crc ^ u32::from_le_bytes([chunk[0], chunk[1], chunk[2], chunk[3]]);
        let high = u32::from_le_bytes([chunk[4], chunk[5], chunk[6], chunk[7]]);
        crc = t[7][(low & 0xFF) as usize]
            ^ t[6][(low >> 8 & 0xFF) as usize]
            ^ t[5][(low >> 16 & 0xFF) as usize]
            ^ t[4][(low >> 24) as usize]
            ^ t[3][(high & 0xFF) as usize]
            ^ t[2][(high >> 8 & 0xFF) as usize]
            ^ t[1][(high >> 16 & 0xFF) as usize]
            ^ t[0][(high >> 24) as usize];
    }
    for &byte in rest {
        crc = t[0][((crc ^ byte as u32) & 0xFF) as usize] ^ (crc >> 8);
    }
    !crc
}

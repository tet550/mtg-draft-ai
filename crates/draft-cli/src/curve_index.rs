// Colexicographic rank of the five separators of six bins, for fixed total <=23.
pub fn index(counts: [u8; 6]) -> usize {
    const CHOOSE: [[usize; 6]; 28] = {
        let mut a = [[0; 6]; 28];
        let mut i = 0;
        while i < 28 {
            a[i][0] = 1;
            let mut j = 1;
            while j <= i && j <= 5 {
                a[i][j] = a[i - 1][j - 1] + a[i - 1][j];
                j += 1;
            }
            i += 1;
        }
        a
    };
    let mut pos = 0;
    let mut rank = 0;
    for i in 0..5 {
        pos += counts[i] as usize;
        rank += CHOOSE[pos][i + 1];
        pos += 1;
    }
    rank
}

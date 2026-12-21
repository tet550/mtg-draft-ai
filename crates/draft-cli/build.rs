// Exact expectation under a uniform shuffle. Group deals by the first 12
// cards seen, so every deck can reuse the same conditional expectations.
#[path = "src/curve_index.rs"]
mod curve_index;
use curve_index::index;

fn choose(n: usize, k: usize) -> u64 {
    (1..=k).fold(1, |v, i| v * (n + 1 - i) as u64 / i as u64)
}
fn visit<const N: usize>(mut a: [u8; N], i: usize, n: u8, f: &mut impl FnMut([u8; N])) {
    if i + 1 == N {
        a[i] = n;
        f(a);
        return;
    }
    for v in 0..=n {
        a[i] = v;
        visit(a, i + 1, n - v, f);
    }
}
#[derive(Clone, Copy, Default)]
struct Hand {
    cards: [u8; 7],
    spent: u8,
    t4: u8,
}
impl Hand {
    fn turn(&mut self, t: u8, actions: &[[[u8; 6]; 144]; 6]) {
        let [land, a, b, c, d, e, _] = self.cards;
        let key = a.min(5) + 6 * (b.min(2) + 3 * (c.min(1) + 2 * (d.min(1) + 2 * e.min(1))));
        let action = actions[t.min(land) as usize][key as usize];
        self.spent += action[0];
        for i in 1..6 {
            self.cards[i] -= action[i];
        }
        if t == 4 {
            self.t4 = self.spent;
        }
    }
}
type Raw = Vec<Vec<[u64; 3]>>;
struct Deals {
    raw: Raw,
    actions: [[[u8; 6]; 144]; 6],
}
impl Deals {
    fn draw(&mut self, seen: [u8; 7], play: Hand, draw: Hand, t: u8, w: u64) {
        if t == 6 {
            let n = 12 - seen[0] as usize;
            let row = &mut self.raw[n][index(seen[1..].try_into().unwrap())];
            row[0] += w * 2;
            row[1] += w * u64::from(play.t4 + draw.t4);
            row[2] += w * u64::from(play.spent + draw.spent);
            return;
        }
        let mut p = play;
        p.turn(t, &self.actions);
        for i in 0..7 {
            let (mut s, mut a, mut b) = (seen, p, draw);
            s[i] += 1;
            a.cards[i] += 1; // Play draws after action (last draw unused).
            b.cards[i] += 1;
            b.turn(t, &self.actions);
            self.draw(s, a, b, t + 1, w);
        }
    }
}
fn action(mut k: usize) -> [u8; 6] {
    let mut a = [0; 6];
    for (i, r) in [6, 3, 2, 2, 2].into_iter().enumerate() {
        a[i + 1] = (k % r) as u8;
        a[0] += a[i + 1] * (i + 1) as u8;
        k /= r;
    }
    a
}
fn main() {
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed=src/curve_index.rs");
    let size = |n| choose(n + 5, 5) as usize;
    // Maximize spend, then number of spells, then prefer the larger spell.
    let actions = std::array::from_fn(|mana| {
        std::array::from_fn(|k| {
            let hand = action(k);
            (0..144)
                .map(action)
                .filter(|a| a[0] as usize <= mana && (1..6).all(|i| a[i] <= hand[i]))
                .max_by_key(|a| (a[0], a[1..].iter().sum::<u8>()))
                .unwrap()
        })
    });
    let mut deals = Deals {
        actions,
        raw: (0..=12).map(|n| vec![[0; 3]; size(n)]).collect(),
    };
    visit([0; 7], 0, 7, &mut |seen| {
        let mut n = 7;
        let mut weight = 1;
        for c in seen {
            weight *= choose(n, c as usize);
            n -= c as usize;
        }
        let hand = Hand {
            cards: seen,
            ..Hand::default()
        };
        deals.draw(seen, hand, hand, 1, weight);
    });
    let mut prev = Vec::<[f64; 2]>::new();
    for n in 0..=23 {
        let mut table = vec![[0.; 2]; size(n)];
        let prob = if n <= 12 {
            choose(23, n) as f64 * choose(17, 12 - n) as f64 / choose(40, 12) as f64
        } else {
            0.
        };
        visit([0; 6], 0, n as u8, &mut |counts| {
            let idx = index(counts);
            let row = &mut table[idx];
            if let Some(raw) = deals.raw.get(n) {
                let [w, a, b] = raw[idx];
                *row = [prob * a as f64 / w as f64, prob * b as f64 / w as f64];
            }
            // Randomly deleting one spell preserves uniform sampling for
            // each smaller number of drawn spells.
            for i in 0..6 {
                if counts[i] == 0 {
                    continue;
                }
                let mut sub = counts;
                sub[i] -= 1;
                let values = prev[index(sub)];
                for j in 0..2 {
                    row[j] += values[j] * counts[i] as f64 / n as f64;
                }
            }
        });
        prev = table;
    }
    let bytes: Vec<u8> = prev
        .into_iter()
        .flatten()
        .flat_map(|v| (v as f32).to_le_bytes())
        .collect();
    std::fs::write(
        std::path::PathBuf::from(std::env::var_os("OUT_DIR").unwrap()).join("mana.bin"),
        bytes,
    )
    .unwrap();
}

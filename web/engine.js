// 計算（crates/draft-web を WebAssembly にしたもの）の呼び出し。命令の一覧は crates/draft-web/src/lib.rs にある。

/** コンパイル済みの WebAssembly から、命令を実行する関数を作る。例: engine('pack', 卓, ピックの配列) */
export async function connect(module) {
  const { exports } = await WebAssembly.instantiate(module, {});
  const encoder = new TextEncoder(), decoder = new TextDecoder();
  return (...words) => {
    const bytes = encoder.encode(words.flat().join(' '));
    const at = exports.input(bytes.length);
    new Uint8Array(exports.memory.buffer, at, bytes.length).set(bytes);
    const size = exports.run();
    const answer = JSON.parse(decoder.decode(new Uint8Array(exports.memory.buffer, exports.output(), size)));
    if (answer?.error) throw new Error(answer.error);
    return answer;
  };
}

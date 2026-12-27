// 時間のかかる計算（AI予想と理論最善デッキ）を、画面を止めずに行う。
// 最初にコンパイル済みの WebAssembly を、続けて命令を1つずつ受け取り、{ key: 命令, answer } か { key: 命令, error } を返す。
import { connect } from './engine.js';

let engine;

onmessage = async ({ data }) => {
  if (data instanceof WebAssembly.Module) {
    engine = connect(data);
    return;
  }
  try {
    postMessage({ key: data, answer: (await engine)(data) });
  } catch (error) {
    postMessage({ key: data, error: String(error.message ?? error) });
  }
};

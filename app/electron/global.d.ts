// esbuild 的 ".md" loader 會把 markdown 以字串形式 import
declare module "*.md" {
  const content: string;
  export default content;
}

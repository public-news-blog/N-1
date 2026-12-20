# YCY Brain - autonomous AI newsroom for Blogger (GitHub Actions + local Ollama AI)

## One-time setup (Bengali steps are in the chat)
1. Create a PUBLIC GitHub repo and upload all these files (keep the folder structure).
2. Settings > Secrets and variables > Actions > New repository secret: BLOG_ID, CLIENT_ID, CLIENT_SECRET, REFRESH_TOKEN
3. Settings > Actions > General > Workflow permissions > "Read and write permissions".
4. Actions tab > "YCY Brain" > Run workflow (force = true, dry_run = true first to test, then false).

Neurons: scout, trend, chief, researcher, analyst, writer, critic, healer, peer-review, image-scout, art-director,
retoucher, video-scout, linker/seo, publisher, verifier. Each one is isolated; if one fails, a fallback neuron takes over.

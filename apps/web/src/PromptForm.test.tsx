import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PromptForm, type ModelOption } from "./components/PromptForm";
import { buildGeneratePayload, buildReusePayload } from "./lib/payloads";
import { createDraftFromRequestSnapshot, isVideoAsset } from "./studio";
import { createOutputUrl, formatApiErrorDetail } from "./studioClient";

const storyboardModel: ModelOption = {
  id: "storyboard-video",
  displayName: "Storyboard Video",
  defaultParams: {},
  tags: ["video"],
  isAvailable: true,
  isDefault: true,
  runtimeStatus: "ready",
  availabilityMessage: "Ready",
};

const sdxlModel: ModelOption = {
  id: "sdxl",
  displayName: "SDXL",
  defaultParams: { width: 1024, height: 1024, steps: 30, guidance_scale: 7.5 },
  tags: ["image"],
  isAvailable: true,
  isDefault: true,
  runtimeStatus: "ready",
  availabilityMessage: "Ready",
};

const animeModel: ModelOption = {
  ...sdxlModel,
  id: "anime-sdxl",
  displayName: "Anime SDXL",
  isDefault: false,
};

afterEach(() => {
  cleanup();
});

describe("PromptForm", () => {
  it("builds a 3D request from the shape and detail controls", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();
    const meshModel: ModelOption = {
      ...storyboardModel,
      id: "procedural-mesh",
      displayName: "Procedural Mesh (no weights)",
      defaultParams: { shape: "auto", detail: "medium", output_format: "glb" },
      tags: ["3d"],
    };

    render(
      <PromptForm
        mediaType="3d"
        modelOptions={[meshModel]}
        initialValues={{ mediaType: "3d", modelId: "procedural-mesh", outputFormat: "glb" }}
        submitLabel="生成する"
        onSubmit={handleSubmit}
      />,
    );

    expect(screen.queryByLabelText("避けたい要素")).toBeNull();
    await user.type(screen.getByLabelText("プロンプト"), "青い結晶");
    await user.selectOptions(screen.getByLabelText("形"), "crystal");
    await user.selectOptions(screen.getByLabelText("細かさ"), "high");
    await user.click(screen.getByRole("button", { name: "生成する" }));

    const values = handleSubmit.mock.calls[0][0];
    expect(values).toMatchObject({
      mediaType: "3d",
      modelId: "procedural-mesh",
      prompt: "青い結晶",
      meshShape: "crystal",
      meshDetail: "high",
    });
    expect(buildGeneratePayload(values, null)).toMatchObject({
      output_format: "glb",
      params: { shape: "crystal", detail: "high" },
    });
  });

  it("submits the simple image brief without requiring a separate prompt action", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();

    render(
      <PromptForm
        mediaType="image"
        modelOptions={[storyboardModel]}
        submitLabel="生成する"
        onSubmit={handleSubmit}
      />,
    );

    await user.type(screen.getByLabelText("1. 主役・内容"), "夕暮れの花束");
    await user.click(screen.getByRole("button", { name: "生成する" }));

    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        prompt: "夕暮れの花束, SNS投稿, やわらかい光",
        imageBriefSubject: "夕暮れの花束",
      }),
    );
  });

  it("tells the user a FLUX negative prompt is not applied, and leaves SDXL unchanged", async () => {
    const user = userEvent.setup();
    const sdxlModel: ModelOption = {
      ...storyboardModel,
      id: "sdxl",
      displayName: "SDXL",
      tags: ["image"],
    };
    const fluxModel: ModelOption = {
      ...sdxlModel,
      id: "flux-1-dev",
      displayName: "FLUX.1-dev",
      isDefault: false,
      supportsNegativePrompt: false,
    };

    render(<PromptForm mediaType="image" modelOptions={[sdxlModel, fluxModel]} />);

    expect(screen.queryByRole("note")).toBeNull();
    await user.selectOptions(screen.getByLabelText("モデル"), "flux-1-dev");
    const note = await screen.findByRole("note");
    expect(note.textContent).toContain("flux-1-dev");
    expect(screen.getByLabelText("避けたい要素").getAttribute("aria-describedby")).toBe(
      "negative-prompt-unsupported",
    );

    await user.selectOptions(screen.getByLabelText("モデル"), "sdxl");
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("applies a production image preset to visible controls and submits user overrides", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();

    render(
      <PromptForm
        mediaType="image"
        modelOptions={[sdxlModel, animeModel]}
        submitLabel="生成する"
        onSubmit={handleSubmit}
      />,
    );

    await user.type(screen.getByLabelText("1. 主役・内容"), "夕暮れの花束");
    await user.click(screen.getByRole("button", { name: "ポートレート" }));

    expect(screen.getByRole("button", { name: "ポートレート" }).getAttribute("aria-pressed")).toBe(
      "true",
    );
    expect(screen.getByText(/プリセット「ポートレート」の設定: sdxl \/ 832×1024 \/ 30 ステップ/)).toBeTruthy();

    await user.click(screen.getByRole("tab", { name: "詳細" }));
    const steps = screen.getByLabelText("ステップ数") as HTMLInputElement;
    expect(steps.value).toBe("30");
    await user.clear(steps);
    await user.type(steps, "12");
    expect(screen.getByText(/832×1024 \/ 12 ステップ \/ CFG 6.5/)).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "生成する" }));

    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        modelId: "sdxl",
        width: 832,
        height: 1024,
        steps: 12,
        guidanceScale: 6.5,
        prompt: expect.stringMatching(/^夕暮れの花束, SNS投稿, やわらかい光, portrait photograph/),
        negativePrompt: expect.stringContaining("deformed face"),
      }),
    );
  });

  it("switches to the preset model and keeps the current one when it is not installed", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();
    const { unmount } = render(
      <PromptForm
        mediaType="image"
        modelOptions={[sdxlModel, animeModel]}
        submitLabel="生成する"
        onSubmit={handleSubmit}
      />,
    );

    await user.click(screen.getByRole("button", { name: "アニメ" }));
    await user.click(screen.getByRole("button", { name: "生成する" }));
    expect(handleSubmit).toHaveBeenLastCalledWith(
      expect.objectContaining({ modelId: "anime-sdxl", width: 1024, steps: 28 }),
    );
    unmount();

    render(
      <PromptForm
        mediaType="image"
        modelOptions={[sdxlModel, { ...animeModel, isAvailable: false }]}
        submitLabel="生成する"
        onSubmit={handleSubmit}
      />,
    );
    await user.click(screen.getByRole("button", { name: "シネマティック" }));
    await user.click(screen.getByRole("button", { name: "アニメ" }));
    expect(screen.getByText(/推奨モデル anime-sdxl が未配置のため/)).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "生成する" }));
    expect(handleSubmit).toHaveBeenLastCalledWith(
      expect.objectContaining({
        modelId: "sdxl",
        width: 1024,
        height: 1024,
        prompt: expect.not.stringContaining("cinematic film still"),
      }),
    );
  });

  it("keeps free-form purpose out of the generated prompt and preserves negatives", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();

    render(
      <PromptForm
        mediaType="image"
        modelOptions={[storyboardModel]}
        submitLabel="生成する"
        onSubmit={handleSubmit}
      />,
    );

    await user.click(screen.getByRole("button", { name: "自由入力" }));
    await user.type(screen.getByLabelText("1. 主役・内容"), "霧の森の小屋");
    await user.type(screen.getByLabelText("避けたい要素"), "文字");
    await user.click(screen.getByRole("button", { name: "生成する" }));

    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        prompt: "霧の森の小屋, やわらかい光",
        negativePrompt: "文字",
      }),
    );
  });

  it("builds an editable simple image brief before generation", async () => {
    const user = userEvent.setup();

    render(<PromptForm mediaType="image" modelOptions={[storyboardModel]} />);

    await user.type(screen.getByLabelText("1. 主役・内容"), "夕暮れの花束");
    await user.click(screen.getByRole("button", { name: "プロンプトに反映" }));

    expect((screen.getByLabelText("プロンプト") as HTMLTextAreaElement).value).toContain(
      "夕暮れの花束",
    );
    expect(screen.getByText("作られる内容の要約")).toBeTruthy();
  });

  it("submits structured MusicGen composition and sampling controls", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();
    const audioModel: ModelOption = {
      ...storyboardModel,
      id: "musicgen-small",
      displayName: "MusicGen Small",
      tags: ["audio", "music"],
      defaultParams: {
        duration_seconds: 8,
        guidance_scale: 3,
        temperature: 1,
        top_k: 250,
        top_p: 0,
      },
    };

    render(
      <PromptForm
        mediaType="audio"
        modelOptions={[audioModel]}
        initialValues={{ modelId: "musicgen-small", prompt: "tense trailer cue" }}
        submitLabel="Create music"
        onSubmit={handleSubmit}
      />,
    );

    await user.selectOptions(screen.getByLabelText("ジャンル"), "cinematic");
    await user.selectOptions(
      screen.getByLabelText("構成"),
      "intro, development, climax",
    );
    await user.clear(screen.getByLabelText("楽器"));
    await user.type(screen.getByLabelText("楽器"), "low strings, brass");
    await user.click(screen.getByRole("tab", { name: "詳細" }));
    await user.clear(screen.getByLabelText("ばらつき（Temperature）"));
    await user.type(screen.getByLabelText("ばらつき（Temperature）"), "0.8");
    await user.clear(screen.getByLabelText("Top K"));
    await user.type(screen.getByLabelText("Top K"), "180");
    await user.clear(screen.getByLabelText("Top P"));
    await user.type(screen.getByLabelText("Top P"), "0.9");
    await user.click(screen.getByRole("button", { name: "Create music" }));

    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        mediaType: "audio",
        genre: "cinematic",
        instruments: "low strings, brass",
        structure: "intro, development, climax",
        temperature: 0.8,
        topK: 180,
        topP: 0.9,
      }),
    );
  });

  it("submits an image variation count between one and four", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();

    render(
      <PromptForm
        mediaType="image"
        modelOptions={[storyboardModel]}
        initialValues={{ prompt: "Three lighting passes" }}
        onSubmit={handleSubmit}
      />,
    );

    await user.click(screen.getByRole("tab", { name: "詳細" }));
    await user.clear(screen.getByLabelText("作る枚数"));
    await user.type(screen.getByLabelText("作る枚数"), "3");
    await user.click(screen.getByRole("button", { name: "生成する" }));

    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ variationCount: 3 }),
    );
  });

  it("shows and submits long-form duration and stride only for long-form models", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();
    const shortModel: ModelOption = {
      ...storyboardModel,
      id: "musicgen-small",
      displayName: "MusicGen Small",
      tags: ["audio", "music"],
      defaultParams: { duration_seconds: 8 },
    };
    const longModel: ModelOption = {
      ...storyboardModel,
      id: "musicgen-long-form",
      displayName: "MusicGen Small Long-form",
      tags: ["audio", "music", "long-form"],
      defaultParams: {
        duration_seconds: 45,
        extend_stride_seconds: 18,
      },
    };

    render(
      <PromptForm
        mediaType="audio"
        modelOptions={[shortModel, longModel]}
        initialValues={{ modelId: "musicgen-small", prompt: "long evolving cue" }}
        submitLabel="Create music"
        onSubmit={handleSubmit}
      />,
    );

    expect(screen.queryByLabelText("延長の間隔（秒）")).toBeNull();
    await user.selectOptions(screen.getByLabelText("モデル"), "musicgen-long-form");

    const duration = screen.getByLabelText("長さ（秒）") as HTMLInputElement;
    const stride = screen.getByLabelText("延長の間隔（秒）") as HTMLInputElement;
    expect(duration.min).toBe("31");
    expect(duration.max).toBe("120");
    expect(duration.value).toBe("45");
    expect(stride.min).toBe("5");
    expect(stride.max).toBe("29");
    expect(stride.value).toBe("18");

    await user.clear(duration);
    await user.type(duration, "60");
    await user.clear(stride);
    await user.type(stride, "10");
    await user.click(screen.getByRole("button", { name: "Create music" }));
    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        modelId: "musicgen-long-form",
        durationSeconds: 60,
        extendStrideSeconds: 10,
      }),
    );

    await user.selectOptions(screen.getByLabelText("モデル"), "musicgen-small");
    expect(screen.queryByLabelText("延長の間隔（秒）")).toBeNull();
    expect((screen.getByLabelText("長さ（秒）") as HTMLInputElement).max).toBe("30");
  });

  it("applies and preserves long-form defaults when it is the first available audio model", async () => {
    const user = userEvent.setup();
    const unavailableShort: ModelOption = {
      ...storyboardModel,
      id: "musicgen-small",
      displayName: "MusicGen Small",
      tags: ["audio", "music"],
      defaultParams: { duration_seconds: 8 },
      isAvailable: false,
    };
    const availableLong: ModelOption = {
      ...storyboardModel,
      id: "musicgen-long-form",
      displayName: "MusicGen Small Long-form",
      tags: ["audio", "music", "long-form"],
      defaultParams: {
        duration_seconds: 45,
        extend_stride_seconds: 18,
      },
    };

    render(
      <PromptForm
        mediaType="audio"
        modelOptions={[unavailableShort, availableLong]}
        initialValues={{ modelId: "musicgen-small" }}
      />,
    );

    await waitFor(() => {
      expect((screen.getByLabelText("モデル") as HTMLSelectElement).value).toBe(
        "musicgen-long-form",
      );
    });
    expect((screen.getByLabelText("長さ（秒）") as HTMLInputElement).value).toBe(
      "45",
    );
    expect(
      (screen.getByLabelText("延長の間隔（秒）") as HTMLInputElement).value,
    ).toBe("18");
    await user.click(screen.getByRole("button", { name: "夢見心地なループ" }));
    expect((screen.getByLabelText("長さ（秒）") as HTMLInputElement).value).toBe(
      "45",
    );
  });

  it("keeps non-preset MusicGen values visible and submits them unchanged", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();
    const audioModel: ModelOption = {
      ...storyboardModel,
      id: "musicgen-small",
      displayName: "MusicGen Small",
      tags: ["audio", "music"],
    };

    render(
      <PromptForm
        mediaType="audio"
        modelOptions={[audioModel]}
        initialValues={{
          modelId: "musicgen-small",
          prompt: "restored cue",
          mood: "warm",
          genre: "lo-fi",
          structure: "intro-outro",
        }}
        submitLabel="Create music"
        onSubmit={handleSubmit}
      />,
    );

    expect((screen.getByLabelText("雰囲気") as HTMLSelectElement).value).toBe("warm");
    expect(screen.getByRole("option", { name: "warm（復元）" })).toBeTruthy();
    expect((screen.getByLabelText("ジャンル") as HTMLSelectElement).value).toBe("lo-fi");
    expect(screen.getByRole("option", { name: "lo-fi（復元）" })).toBeTruthy();
    expect((screen.getByLabelText("構成") as HTMLSelectElement).value).toBe(
      "intro-outro",
    );
    expect(screen.getByRole("option", { name: "intro-outro（復元）" })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Create music" }));

    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        mood: "warm",
        genre: "lo-fi",
        structure: "intro-outro",
      }),
    );
  });

  it("submits normalized video composer values", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();

    render(
      <PromptForm
        mediaType="video"
        modelOptions={[storyboardModel]}
        initialValues={{
          modelId: "storyboard-video",
          outputFormat: "gif",
          prompt: "verification storyboard",
          negativePrompt: "flat lighting",
          width: 320,
          height: 180,
          durationSeconds: 2,
          cameraMotion: "push-in",
          visualStyle: "storyboard",
        }}
        submitLabel="Create video"
        onSubmit={handleSubmit}
      />,
    );

    await user.click(screen.getByRole("button", { name: "Create video" }));

    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        mediaType: "video",
        modelId: "storyboard-video",
        prompt: "verification storyboard",
        negativePrompt: "flat lighting",
        width: 320,
        height: 180,
        durationSeconds: 2,
        cameraMotion: "push-in",
        visualStyle: "storyboard",
      }),
    );
  });

  it("names an unavailable runtime and points to the setup screen", () => {
    render(
      <PromptForm
        mediaType="video"
        modelOptions={[
          storyboardModel,
          {
            ...storyboardModel,
            id: "learned-video",
            displayName: "CogVideoX-2B",
            isAvailable: false,
            isDefault: false,
            runtimeStatus: "missing_files",
            availabilityMessage: "CogVideoX model_index.json is missing.",
          },
        ]}
        initialValues={{ modelId: "storyboard-video", outputFormat: "gif" }}
      />,
    );

    const note = screen.getByRole("status").textContent ?? "";
    expect(note).toContain("未配置: CogVideoX-2B");
    expect(note).toContain("「準備」画面");
    expect(
      (screen.getByRole("option", { name: /CogVideoX-2B/ }) as HTMLOptionElement)
        .disabled,
    ).toBe(true);
  });

  it("switches an unavailable initial model to an available local model", async () => {
    const user = userEvent.setup();
    const handleSubmit = vi.fn();

    render(
      <PromptForm
        mediaType="video"
        modelOptions={[
          {
            ...storyboardModel,
            id: "missing-video",
            isAvailable: false,
            isDefault: true,
            runtimeStatus: "missing_files",
          },
          storyboardModel,
        ]}
        initialValues={{ modelId: "missing-video", outputFormat: "gif", prompt: "test scene" }}
        submitLabel="Create video"
        onSubmit={handleSubmit}
      />,
    );

    await waitFor(() => {
      expect((screen.getByLabelText("モデル") as HTMLSelectElement).value).toBe(
        "storyboard-video",
      );
    });
    await user.click(screen.getByRole("button", { name: "Create video" }));

    expect(handleSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ modelId: "storyboard-video" }),
    );
  });
});

describe("studio helpers", () => {
  it("normalizes output paths served by the API static mount", () => {
    expect(createOutputUrl("outputs/images/sample.png")).toBe(
      "http://127.0.0.1:8000/outputs/images/sample.png",
    );
    expect(createOutputUrl("/repo/Creative_AI_Studio/outputs/videos/sample.gif")).toBe(
      "http://127.0.0.1:8000/outputs/videos/sample.gif",
    );
    expect(createOutputUrl("/Users/example/CreativeOutputs/images/sample.png")).toBe(
      "http://127.0.0.1:8000/outputs/images/sample.png",
    );
    expect(createOutputUrl("outputs/issue26/audio/sample.wav")).toBe(
      "http://127.0.0.1:8000/outputs/audio/sample.wav",
    );
    expect(createOutputUrl("/repo/outputs/issue26/audio/sample.wav")).toBe(
      "http://127.0.0.1:8000/outputs/audio/sample.wav",
    );
  });

  it("builds generate and reuse payloads with project binding", () => {
    const values = {
      mediaType: "video" as const,
      modelId: "storyboard-video",
      outputFormat: "gif",
      prompt: "verification storyboard",
      negativePrompt: "flat lighting",
      imageBriefPurpose: "SNS投稿",
      imageBriefSubject: "",
      imageBriefMood: "やわらかい光",
      width: 320,
      height: 180,
      steps: 30,
      guidanceScale: 7.5,
      variationCount: 1,
      loraPath: "",
      loraScale: 0.8,
      seed: 123,
      durationSeconds: 2,
      extendStrideSeconds: null,
      bpm: 96,
      mood: "dreamy",
      genre: "electronic",
      instruments: "warm analog synth, soft percussion",
      structure: "seamless loop",
      temperature: 1,
      topK: 250,
      topP: 0,
      cameraMotion: "push-in",
      visualStyle: "storyboard",
      meshShape: "auto",
      meshDetail: "medium",
    };

    expect(buildGeneratePayload(values, "project_1")).toEqual({
      prompt: "verification storyboard",
      negative_prompt: "flat lighting",
      model_id: "storyboard-video",
      seed: 123,
      project_id: "project_1",
      output_format: "gif",
      params: {
        width: 320,
        height: 180,
        duration_seconds: 2,
        camera_motion: "push-in",
        visual_style: "storyboard",
      },
    });
    expect(buildReusePayload(values, null)).toMatchObject({
      action: "variation",
      project_id: null,
      output_format: "gif",
    });
  });

  it("restores all structured MusicGen controls from a request snapshot", () => {
    expect(
      createDraftFromRequestSnapshot({
        media_type: "audio",
        prompt: "cinematic tension cue",
        negative_prompt: null,
        model_id: "musicgen-long-form",
        seed: 17,
        output_format: "wav",
        params: {
          duration_seconds: 45,
          extend_stride_seconds: 10,
          guidance_scale: 3.5,
          bpm: 84,
          mood: "dark",
          genre: "cinematic",
          instruments: "low strings, brass",
          structure: "intro, development, climax",
          temperature: 0.8,
          top_k: 180,
          top_p: 0.9,
        },
      }),
    ).toMatchObject({
      mediaType: "audio",
      genre: "cinematic",
      instruments: "low strings, brass",
      structure: "intro, development, climax",
      temperature: 0.8,
      topK: 180,
      topP: 0.9,
      extendStrideSeconds: 10,
    });
  });

  it("recognizes gif and saved video assets", () => {
    expect(isVideoAsset("outputs/videos/board.gif")).toBe(true);
    expect(isVideoAsset("outputs/videos/render.mp4")).toBe(true);
    expect(isVideoAsset("outputs/images/still.png")).toBe(false);
  });

  it("formats FastAPI validation errors for display", () => {
    expect(
      formatApiErrorDetail([
        { loc: ["body", "prompt"], msg: "Field required", type: "missing" },
        { loc: ["body", "params", "width"], msg: "Input should be a valid integer" },
      ]),
    ).toBe(
      "body.prompt: Field required; body.params.width: Input should be a valid integer",
    );
  });
});

#pragma once
// Portable OpenGL 4.1+ / 4.3 Core function loader via SDL_GL_GetProcAddress.
// Avoids Linux-only GL_GLEXT_PROTOTYPES and <GL/glcorearb.h> so the same C
// host compiles on Linux, macOS (OpenGL 4.1 Core) and Windows (opengl32.dll).
#include <SDL3/SDL.h>
#include <SDL3/SDL_opengl.h>
#include <stdbool.h>
#include <stddef.h>

typedef struct {
    // Required OpenGL 1.2 - 4.1 Core entry points.
    PFNGLACTIVETEXTUREPROC ActiveTexture;
    PFNGLATTACHSHADERPROC AttachShader;
    PFNGLBEGINQUERYPROC BeginQuery;
    PFNGLBINDBUFFERPROC BindBuffer;
    PFNGLBINDFRAMEBUFFERPROC BindFramebuffer;
    PFNGLBINDVERTEXARRAYPROC BindVertexArray;
    PFNGLBLENDFUNCSEPARATEPROC BlendFuncSeparate;
    PFNGLBLENDEQUATIONSEPARATEPROC BlendEquationSeparate;
    PFNGLDELETEBUFFERSPROC DeleteBuffers;
    PFNGLDELETEVERTEXARRAYSPROC DeleteVertexArrays;
    PFNGLDELETEFRAMEBUFFERSPROC DeleteFramebuffers;
    PFNGLBUFFERDATAPROC BufferData;
    PFNGLBUFFERSUBDATAPROC BufferSubData;
    PFNGLCHECKFRAMEBUFFERSTATUSPROC CheckFramebufferStatus;
    PFNGLCOMPILESHADERPROC CompileShader;
    PFNGLCREATEPROGRAMPROC CreateProgram;
    PFNGLCREATESHADERPROC CreateShader;
    PFNGLDELETEPROGRAMPROC DeleteProgram;
    PFNGLDELETESHADERPROC DeleteShader;
    PFNGLDRAWARRAYSINSTANCEDPROC DrawArraysInstanced;
    PFNGLDRAWELEMENTSINSTANCEDPROC DrawElementsInstanced;
    PFNGLENABLEVERTEXATTRIBARRAYPROC EnableVertexAttribArray;
    PFNGLDRAWBUFFERSPROC DrawBuffers;
    PFNGLENDQUERYPROC EndQuery;
    PFNGLFRAMEBUFFERTEXTURE2DPROC FramebufferTexture2D;
    PFNGLFRAMEBUFFERTEXTURELAYERPROC FramebufferTextureLayer;
    PFNGLBLITFRAMEBUFFERPROC BlitFramebuffer;
    PFNGLGENBUFFERSPROC GenBuffers;
    PFNGLGENERATEMIPMAPPROC GenerateMipmap;
    PFNGLGENFRAMEBUFFERSPROC GenFramebuffers;
    PFNGLGENQUERIESPROC GenQueries;
    PFNGLGENVERTEXARRAYSPROC GenVertexArrays;
    PFNGLGETPROGRAMINFOLOGPROC GetProgramInfoLog;
    PFNGLGETPROGRAMIVPROC GetProgramiv;
    PFNGLGETQUERYOBJECTUI64VPROC GetQueryObjectui64v;
    PFNGLGETQUERYOBJECTUIVPROC GetQueryObjectuiv;
    PFNGLGETSHADERINFOLOGPROC GetShaderInfoLog;
    PFNGLGETSHADERIVPROC GetShaderiv;
    PFNGLGETSTRINGIPROC GetStringi;
    PFNGLGETUNIFORMLOCATIONPROC GetUniformLocation;
    PFNGLLINKPROGRAMPROC LinkProgram;
    PFNGLSHADERSOURCEPROC ShaderSource;
    PFNGLTEXIMAGE3DPROC TexImage3D;
    PFNGLTEXSUBIMAGE3DPROC TexSubImage3D;
    PFNGLUNIFORM1FPROC Uniform1f;
    PFNGLUNIFORM1IPROC Uniform1i;
    PFNGLUNIFORM2FPROC Uniform2f;
    PFNGLUNIFORM3FPROC Uniform3f;
    PFNGLUNIFORM3FVPROC Uniform3fv;
    PFNGLUNIFORM4FVPROC Uniform4fv;
    PFNGLUNIFORM4UIVPROC Uniform4uiv;
    PFNGLUNIFORMMATRIX3FVPROC UniformMatrix3fv;
    PFNGLUNIFORMMATRIX4FVPROC UniformMatrix4fv;
    PFNGLUSEPROGRAMPROC UseProgram;
    PFNGLVERTEXATTRIB4FPROC VertexAttrib4f;
    PFNGLVERTEXATTRIBDIVISORPROC VertexAttribDivisor;
    PFNGLVERTEXATTRIBI4UIPROC VertexAttribI4ui;
    PFNGLVERTEXATTRIBIPOINTERPROC VertexAttribIPointer;
    PFNGLVERTEXATTRIBPOINTERPROC VertexAttribPointer;

    // Optional OpenGL 4.2 / 4.3 entry points (NULL in OpenGL 4.1 compat mode).
    PFNGLTEXSTORAGE2DPROC TexStorage2D;
    PFNGLTEXSTORAGE3DPROC TexStorage3D;
    PFNGLDRAWARRAYSINSTANCEDBASEINSTANCEPROC DrawArraysInstancedBaseInstance;
} PxGL;

extern PxGL px_gl;

bool px_gl_load(bool force_gl41);
bool px_gl_is_gl41_compat(void);

// OpenGL 4.1 / 4.3 compatibility helpers.
void px_tex_storage_2d(GLenum target, GLsizei levels, GLenum internalformat,
                       GLsizei width, GLsizei height);
void px_tex_storage_3d(GLenum target, GLsizei levels, GLenum internalformat,
                       GLsizei width, GLsizei height, GLsizei depth);
void px_draw_instanced_tiles(GLsizei vertex_count, GLsizei instance_count,
                             GLuint base_instance, GLuint tile_vbo);

// Redirect GL 1.2 - 4.1 calls through px_gl so Windows opengl32.lib (GL 1.1)
// links cleanly and Linux/macOS share the exact same dispatch table.
#undef glActiveTexture
#undef glAttachShader
#undef glBeginQuery
#undef glBindBuffer
#undef glBindFramebuffer
#undef glBindVertexArray
#undef glBlendFuncSeparate
#undef glBlendEquationSeparate
#undef glDeleteBuffers
#undef glDeleteVertexArrays
#undef glDeleteFramebuffers
#undef glBufferData
#undef glBufferSubData
#undef glCheckFramebufferStatus
#undef glCompileShader
#undef glCreateProgram
#undef glCreateShader
#undef glDeleteProgram
#undef glDeleteShader
#undef glDrawArraysInstanced
#undef glDrawElementsInstanced
#undef glEnableVertexAttribArray
#undef glDrawBuffers
#undef glEndQuery
#undef glFramebufferTexture2D
#undef glFramebufferTextureLayer
#undef glBlitFramebuffer
#undef glGenBuffers
#undef glGenerateMipmap
#undef glGenFramebuffers
#undef glGenQueries
#undef glGenVertexArrays
#undef glGetProgramInfoLog
#undef glGetProgramiv
#undef glGetQueryObjectui64v
#undef glGetQueryObjectuiv
#undef glGetShaderInfoLog
#undef glGetShaderiv
#undef glGetStringi
#undef glGetUniformLocation
#undef glLinkProgram
#undef glShaderSource
#undef glTexImage3D
#undef glTexSubImage3D
#undef glUniform1f
#undef glUniform1i
#undef glUniform2f
#undef glUniform3f
#undef glUniform3fv
#undef glUniform4fv
#undef glUniform4uiv
#undef glUniformMatrix3fv
#undef glUniformMatrix4fv
#undef glUseProgram
#undef glVertexAttribDivisor
#undef glVertexAttribIPointer
#undef glVertexAttribPointer

#define glActiveTexture px_gl.ActiveTexture
#define glAttachShader px_gl.AttachShader
#define glBeginQuery px_gl.BeginQuery
#define glBindBuffer px_gl.BindBuffer
#define glBindFramebuffer px_gl.BindFramebuffer
#define glBindVertexArray px_gl.BindVertexArray
#define glBlendFuncSeparate px_gl.BlendFuncSeparate
#define glBlendEquationSeparate px_gl.BlendEquationSeparate
#define glDeleteBuffers px_gl.DeleteBuffers
#define glDeleteVertexArrays px_gl.DeleteVertexArrays
#define glDeleteFramebuffers px_gl.DeleteFramebuffers
#define glBufferData px_gl.BufferData
#define glBufferSubData px_gl.BufferSubData
#define glCheckFramebufferStatus px_gl.CheckFramebufferStatus
#define glCompileShader px_gl.CompileShader
#define glCreateProgram px_gl.CreateProgram
#define glCreateShader px_gl.CreateShader
#define glDeleteProgram px_gl.DeleteProgram
#define glDeleteShader px_gl.DeleteShader
#define glDrawArraysInstanced px_gl.DrawArraysInstanced
#define glDrawElementsInstanced px_gl.DrawElementsInstanced
#define glEnableVertexAttribArray px_gl.EnableVertexAttribArray
#define glDrawBuffers px_gl.DrawBuffers
#define glEndQuery px_gl.EndQuery
#define glFramebufferTexture2D px_gl.FramebufferTexture2D
#define glFramebufferTextureLayer px_gl.FramebufferTextureLayer
#define glBlitFramebuffer px_gl.BlitFramebuffer
#define glGenBuffers px_gl.GenBuffers
#define glGenerateMipmap px_gl.GenerateMipmap
#define glGenFramebuffers px_gl.GenFramebuffers
#define glGenQueries px_gl.GenQueries
#define glGenVertexArrays px_gl.GenVertexArrays
#define glGetProgramInfoLog px_gl.GetProgramInfoLog
#define glGetProgramiv px_gl.GetProgramiv
#define glGetQueryObjectui64v px_gl.GetQueryObjectui64v
#define glGetQueryObjectuiv px_gl.GetQueryObjectuiv
#define glGetShaderInfoLog px_gl.GetShaderInfoLog
#define glGetShaderiv px_gl.GetShaderiv
#define glGetStringi px_gl.GetStringi
#define glGetUniformLocation px_gl.GetUniformLocation
#define glLinkProgram px_gl.LinkProgram
#define glShaderSource px_gl.ShaderSource
#define glTexImage3D px_gl.TexImage3D
#define glTexSubImage3D px_gl.TexSubImage3D
#define glUniform1f px_gl.Uniform1f
#define glUniform1i px_gl.Uniform1i
#define glUniform2f px_gl.Uniform2f
#define glUniform3f px_gl.Uniform3f
#define glUniform3fv px_gl.Uniform3fv
#define glUniform4fv px_gl.Uniform4fv
#define glUniform4uiv px_gl.Uniform4uiv
#define glUniformMatrix3fv px_gl.UniformMatrix3fv
#define glUniformMatrix4fv px_gl.UniformMatrix4fv
#define glUseProgram px_gl.UseProgram
#define glVertexAttrib4f px_gl.VertexAttrib4f
#define glVertexAttribDivisor px_gl.VertexAttribDivisor
#define glVertexAttribI4ui px_gl.VertexAttribI4ui
#define glVertexAttribIPointer px_gl.VertexAttribIPointer
#define glVertexAttribPointer px_gl.VertexAttribPointer
